from flask import Flask, render_template, request, redirect, url_for, jsonify
import sqlite3
from pathlib import Path
from datetime import date, timedelta, datetime


app = Flask(__name__)

# Path to the SQLite database file (created automatically if it does not exist)
DB_PATH = Path("study_sessions.db")
# Weekly goal: progress resets each week (Sunday–Saturday)
WEEKLY_GOAL_HOURS = 30


# ---------------------------------------------------------------------------
# Database initialisation
# ---------------------------------------------------------------------------

def init_db():
    """Create the sessions table and timer_state table if they do not exist.
    Also runs migrations (e.g. adding the notes column to older databases)."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()

        # --- Study sessions table ---
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                study_date TEXT NOT NULL,
                hours REAL NOT NULL,
                topic TEXT NOT NULL,
                notes TEXT DEFAULT ''
            )
            """
        )

        # Migration: add optional notes column for databases created before this change
        cursor.execute("SELECT COUNT(*) FROM pragma_table_info('sessions') WHERE name='notes'")
        if cursor.fetchone()[0] == 0:
            cursor.execute("ALTER TABLE sessions ADD COLUMN notes TEXT DEFAULT ''")

        # --- Timer state table ---
        # Only ever holds one row (id = 1).
        # start_time: ISO-8601 datetime string when the timer was last started,
        #             or NULL when the timer is not running.
        # topic:      what is being studied during the current (or most recent) session.
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS timer_state (
                id        INTEGER PRIMARY KEY CHECK (id = 1),
                start_time TEXT,
                topic      TEXT DEFAULT ''
            )
            """
        )
        # Ensure the single state row exists
        cursor.execute(
            "INSERT OR IGNORE INTO timer_state (id, start_time, topic) VALUES (1, NULL, '')"
        )

        # --- Day notes table ---
        # One optional free-form notes entry per calendar date.
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS day_notes (
                date  TEXT PRIMARY KEY,
                notes TEXT DEFAULT ''
            )
            """
        )

        conn.commit()


# ---------------------------------------------------------------------------
# Sessions helpers
# ---------------------------------------------------------------------------

def add_session(study_date: str, hours: float, topic: str, notes: str = "") -> None:
    """Insert a new study session into the database. Notes are optional."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO sessions (study_date, hours, topic, notes) VALUES (?, ?, ?, ?)",
            (study_date, hours, topic, (notes or "").strip()),
        )
        conn.commit()


def get_all_sessions():
    """Return all study sessions, most recent first.
    Each row: (study_date, hours, topic, notes)."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT study_date, hours, topic, COALESCE(notes, '') "
            "FROM sessions ORDER BY study_date DESC, id DESC"
        )
        rows = cursor.fetchall()
    return rows


def get_current_week_bounds():
    """Return (sunday, saturday) as date objects for the current week
    (week resets on Sunday)."""
    today = date.today()
    # weekday(): Monday=0, Sunday=6. (weekday + 1) % 7 = days since Sunday.
    days_since_sunday = (today.weekday() + 1) % 7
    sunday = today - timedelta(days=days_since_sunday)
    saturday = sunday + timedelta(days=6)
    return sunday, saturday


def get_weekly_hours(week_start: date, week_end: date) -> float:
    """Return the sum of study hours for sessions between week_start and
    week_end (inclusive)."""
    start_str = week_start.isoformat()
    end_str = week_end.isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT SUM(hours) FROM sessions WHERE study_date >= ? AND study_date <= ?",
            (start_str, end_str),
        )
        result = cursor.fetchone()[0]
    return float(result) if result is not None else 0.0


def get_hours_per_day_for_month(year: int, month: int):
    """Return a list of dicts, one per calendar day in the given month.

    Each dict: {'day': int, 'date_str': 'YYYY-MM-DD', 'hours': float,
                'weekday': int (0=Sun … 6=Sat)}.
    Days with no sessions have hours=0.
    Also returns 'first_weekday' (0=Sun…6=Sat) so the template can offset
    the grid to the correct starting column.
    """
    import calendar
    # Number of days in the requested month
    _, days_in_month = calendar.monthrange(year, month)

    # Fetch all session totals for this month in one query
    start_str = date(year, month, 1).isoformat()
    end_str   = date(year, month, days_in_month).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT study_date, SUM(hours) FROM sessions "
            "WHERE study_date >= ? AND study_date <= ? GROUP BY study_date",
            (start_str, end_str),
        )
        by_date = {row[0]: float(row[1]) for row in cursor.fetchall()}

    # Build one entry per calendar day
    days = []
    for d in range(1, days_in_month + 1):
        day_date = date(year, month, d)
        date_str = day_date.isoformat()
        # Python weekday(): Mon=0 … Sun=6  →  convert to Sun=0 … Sat=6
        weekday_sun0 = (day_date.weekday() + 1) % 7
        days.append({
            "day":      d,
            "date_str": date_str,
            "hours":    by_date.get(date_str, 0.0),
            "weekday":  weekday_sun0,
        })

    # Offset of the 1st of the month (used to blank leading cells in the grid)
    first_weekday = days[0]["weekday"]
    return days, first_weekday


def get_hours_per_day_for_week(week_start: date, week_end: date):
    """Return a list of 7 dicts, one per day Sun–Sat:
    {'date': date_obj, 'date_str': 'YYYY-MM-DD', 'label': 'Sun 3/3', 'hours': float}.
    Days with no sessions have hours=0."""
    day_names = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    start_str = week_start.isoformat()
    end_str = week_end.isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT study_date, SUM(hours) FROM sessions "
            "WHERE study_date >= ? AND study_date <= ? GROUP BY study_date",
            (start_str, end_str),
        )
        by_date = {row[0]: float(row[1]) for row in cursor.fetchall()}

    result = []
    for i in range(7):
        d = week_start + timedelta(days=i)
        date_str = d.isoformat()
        result.append({
            "date": d,
            "date_str": date_str,
            "label": f"{day_names[i]} {d.month}/{d.day}",
            "hours": by_date.get(date_str, 0.0),
        })
    return result


# ---------------------------------------------------------------------------
# Timer state helpers
# ---------------------------------------------------------------------------

def get_timer_state():
    """Return (start_time_str_or_None, topic) from the single timer_state row."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT start_time, topic FROM timer_state WHERE id = 1")
        row = cursor.fetchone()
    return row if row else (None, "")


def set_timer_state(start_time, topic):
    """Update the single timer_state row.
    Pass start_time=None to mark the timer as stopped."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE timer_state SET start_time = ?, topic = ? WHERE id = 1",
            (start_time, topic),
        )
        conn.commit()


def get_today_total_seconds() -> float:
    """Return the total seconds of saved sessions for today (does NOT include
    any currently running timer — callers add that separately if needed)."""
    today_str = date.today().isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT SUM(hours) FROM sessions WHERE study_date = ?", (today_str,)
        )
        result = cursor.fetchone()[0]
    return float(result or 0) * 3600  # convert hours → seconds


# ---------------------------------------------------------------------------
# Timer API routes
# ---------------------------------------------------------------------------

@app.route("/api/monthly")
def monthly_data():
    """GET — return hours-per-day for a given month as JSON.

    Query params: year (int), month (int). Defaults to the current month.

    Response: {
        year: int, month: int, month_name: str,
        days: [{day, date_str, hours, weekday}, ...],
        first_weekday: int   (0=Sun … 6=Sat, used to offset the grid)
    }
    """
    today = date.today()
    try:
        year  = int(request.args.get("year",  today.year))
        month = int(request.args.get("month", today.month))
        # Clamp to valid range
        month = max(1, min(12, month))
    except ValueError:
        year, month = today.year, today.month

    days, first_weekday = get_hours_per_day_for_month(year, month)
    import calendar
    month_name = calendar.month_name[month]

    return jsonify({
        "year":         year,
        "month":        month,
        "month_name":   month_name,
        "days":         days,
        "first_weekday": first_weekday,
    })


@app.route("/api/day")
def day_detail():
    """GET — return session breakdown and day notes for a single date.

    Query param: date (YYYY-MM-DD)

    Response: {
        date, total_hours,
        sessions: [{hours, topic, notes}, ...],
        day_notes: str
    }
    """
    date_str = request.args.get("date", "").strip()
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date"}), 400

    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT hours, topic, COALESCE(notes, '') FROM sessions "
            "WHERE study_date = ? ORDER BY id",
            (date_str,),
        )
        sessions = [
            {"hours": r[0], "topic": r[1], "notes": r[2]}
            for r in cursor.fetchall()
        ]
        cursor.execute("SELECT notes FROM day_notes WHERE date = ?", (date_str,))
        row = cursor.fetchone()
        day_notes = row[0] if row else ""

    return jsonify({
        "date": date_str,
        "total_hours": sum(s["hours"] for s in sessions),
        "sessions": sessions,
        "day_notes": day_notes,
    })


@app.route("/api/day-notes", methods=["POST"])
def save_day_notes():
    """POST — upsert a free-form notes entry for a given calendar date.

    Request body (JSON): { "date": "YYYY-MM-DD", "notes": "..." }
    Response:            { "saved": true }
    """
    data = request.get_json(force=True) or {}
    date_str = (data.get("date") or "").strip()
    notes = (data.get("notes") or "").strip()
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date"}), 400

    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO day_notes (date, notes) VALUES (?, ?) "
            "ON CONFLICT(date) DO UPDATE SET notes = excluded.notes",
            (date_str, notes),
        )
        conn.commit()
    return jsonify({"saved": True})


@app.route("/api/timer/status")
def timer_status():
    """GET — return the current timer state as JSON.

    Response fields:
      running          bool   – whether the timer is currently ticking
      start_time       str|null – ISO-8601 start datetime (null if stopped)
      topic            str   – subject being studied
      elapsed_seconds  float – seconds since the timer was started (0 if stopped)
      today_total_seconds float – total seconds studied today including live elapsed
    """
    start_time_str, topic = get_timer_state()
    running = start_time_str is not None
    elapsed_seconds = 0.0

    if running:
        # Calculate how many seconds have passed since the timer was started
        start_dt = datetime.fromisoformat(start_time_str)
        elapsed_seconds = (datetime.now() - start_dt).total_seconds()

    # Today's total = saved sessions + live running time (if any)
    today_total = get_today_total_seconds()
    if running:
        today_total += elapsed_seconds

    return jsonify({
        "running": running,
        "start_time": start_time_str,
        "topic": topic,
        "elapsed_seconds": elapsed_seconds,
        "today_total_seconds": today_total,
    })


@app.route("/api/timer/start", methods=["POST"])
def timer_start():
    """POST — start the timer.

    Request body (JSON): { "topic": "string" }
    Response:            { "started": true, "start_time": "...", "topic": "..." }
    """
    data = request.get_json(force=True) or {}
    topic = (data.get("topic") or "").strip() or "Untitled"
    start_time_str = datetime.now().isoformat()
    set_timer_state(start_time_str, topic)
    return jsonify({"started": True, "start_time": start_time_str, "topic": topic})


@app.route("/api/timer/stop", methods=["POST"])
def timer_stop():
    """POST — stop the timer and automatically save the session.

    Response: { "saved": bool, "hours": float, "elapsed_seconds": float }
    If the timer was not running, saved=false is returned with no side effects.
    """
    start_time_str, topic = get_timer_state()

    if not start_time_str:
        # Timer was already stopped — nothing to do
        return jsonify({"saved": False, "message": "Timer was not running", "hours": 0})

    # Compute elapsed time
    start_dt = datetime.fromisoformat(start_time_str)
    elapsed_seconds = (datetime.now() - start_dt).total_seconds()
    hours = elapsed_seconds / 3600

    # Persist as a study session (only if meaningful — more than 1 second)
    if elapsed_seconds >= 1:
        add_session(date.today().isoformat(), hours, topic)

    # Clear the running timer
    set_timer_state(None, "")

    return jsonify({"saved": True, "hours": hours, "elapsed_seconds": elapsed_seconds})


# ---------------------------------------------------------------------------
# Main page route
# ---------------------------------------------------------------------------

@app.route("/", methods=["GET", "POST"])
def index():
    """Main page.

    - On GET:  show the form, this week's hours, weekly progress bar,
               calendar view, and study history.
    - On POST: save the submitted session (including optional notes),
               then redirect back to GET.
    """
    if request.method == "POST":
        study_date = request.form.get("study_date", "").strip()
        hours_raw = request.form.get("hours", "").strip()
        topic = request.form.get("topic", "").strip()
        notes = request.form.get("notes", "").strip()

        # Simple validation for hours (ignore invalid or negative values)
        try:
            hours = float(hours_raw)
        except ValueError:
            hours = 0.0

        if study_date and topic and hours > 0:
            add_session(study_date, hours, topic, notes)

        # Redirect to GET after handling the form to avoid duplicate submissions
        return redirect(url_for("index"))

    # Current week (Sunday–Saturday) for weekly goal and calendar
    week_start, week_end = get_current_week_bounds()
    weekly_hours = get_weekly_hours(week_start, week_end)
    week_days = get_hours_per_day_for_week(week_start, week_end)
    progress = (
        min(int((weekly_hours / WEEKLY_GOAL_HOURS) * 100), 100)
        if WEEKLY_GOAL_HOURS > 0
        else 0
    )

    today_str = date.today().isoformat()
    # Human-readable week range for the header (e.g. "Mar 3 – Mar 9")
    week_range_label = (
        f"{week_start.strftime('%b')} {week_start.day} "
        f"– {week_end.strftime('%b')} {week_end.day}"
    )

    return render_template(
        "index.html",
        weekly_hours=weekly_hours,
        goal_hours=WEEKLY_GOAL_HOURS,
        progress=progress,
        week_days=week_days,
        week_range_label=week_range_label,
        today=today_str,
    )


if __name__ == "__main__":
    # Make sure the database (and timer_state table) exist before starting
    init_db()
    # debug=True is helpful during development; remove or set to False in production
    app.run(debug=True, port=8080)
