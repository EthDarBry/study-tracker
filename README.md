# Study Tracker (Flask)

A simple study tracker web app built with **Python Flask**, **HTML**, and **CSS**.
Log study sessions (date, hours, topic, and optional notes), track **weekly progress**
toward a **30-hour goal**, view a **calendar** of the current week, and browse **session history**.

## Features

- **Log sessions** with date, hours, topic, and optional notes
- **Weekly goal** of 30 hours (resets each week, Sunday–Saturday)
- **Progress bar** showing percentage toward the weekly goal
- **Calendar view** of the current week with hours logged per day
- **History table** of all past sessions (stored in a local SQLite database file)

## Requirements

- Python 3.9+ (any modern 3.x version should work)
- pip (Python package installer)

Install Python dependencies:

```bash
pip install -r requirements.txt
```

## Running the app

From the project folder:

```bash
python app.py
```

Then open your browser and go to:

```text
http://127.0.0.1:5000/
```

The app will automatically create a local SQLite file called
`study_sessions.db` in the project folder the first time it runs.

## How it works (high level)

- `app.py`:
  - Sets up the Flask application and SQLite database with a `sessions` table (including optional `notes` column)
  - Uses a **weekly** goal (30 hours); progress is calculated for the current Sunday–Saturday week
  - Provides a single route (`/`) that:
    - On **GET**: shows the form, this week’s hours, progress bar, calendar view, and history
    - On **POST**: saves the submitted session (including notes) and redirects back to GET
- `templates/index.html`:
  - Form for logging a study session (date, hours, topic, optional notes)
  - Summary and progress toward the weekly goal, calendar grid for the current week, and history table
- `static/style.css`:
  - Styles the page (layout, calendar grid, progress bar, form, and table)

To change the weekly goal, edit `WEEKLY_GOAL_HOURS` near the top of `app.py`.

