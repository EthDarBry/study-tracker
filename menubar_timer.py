#!/usr/bin/env python3
"""
menubar_timer.py — macOS menu bar timer for Study Tracker
==========================================================

Displays a live study timer in the macOS menu bar and communicates
with the Flask web app (localhost:5000) via the timer API.

Features
--------
- Shows elapsed time while running, or today's total when stopped.
- Start / Stop with a topic prompt (rumps dialog).
- Today's total accumulates across multiple start/stop cycles in the same day.
- Automatically saves the session to the database when stopped (the Flask
  /api/timer/stop endpoint handles the save).

Requirements
------------
  pip install rumps requests

Usage
-----
  python menubar_timer.py

The Flask app must be running on localhost:5000. Start it first:
  python app.py
"""

import requests
import rumps

# Base URL of the Flask study-tracker app
FLASK_URL = "http://127.0.0.1:8080"

# How often (seconds) to poll the server for updated timer state
POLL_INTERVAL = 1


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def format_seconds(total_seconds: float) -> str:
    """Convert a number of seconds into an HH:MM:SS string.

    Examples:
        format_seconds(0)    → "00:00:00"
        format_seconds(3661) → "01:01:01"
    """
    s = max(0, int(total_seconds))
    h = s // 3600
    m = (s % 3600) // 60
    sec = s % 60
    return f"{h:02d}:{m:02d}:{sec:02d}"


# ---------------------------------------------------------------------------
# Menu bar application
# ---------------------------------------------------------------------------

class StudyTimerMenuBar(rumps.App):
    """macOS menu bar application for the Study Tracker timer.

    The app polls the Flask server once per second in a background thread
    and updates the title / menu items accordingly.
    """

    def __init__(self):
        # Initial title shown before the first server poll
        super().__init__("📚 --:--:--", quit_button=None)

        # ── Menu items ────────────────────────────────────────────────────────
        # The start/stop action button
        self.toggle_item = rumps.MenuItem(
            "▶  Start Timer", callback=self.on_toggle
        )

        # Read-only label showing today's cumulative study time
        # (Clicking it does nothing — it's informational only.)
        self.today_item = rumps.MenuItem("Today: 00:00:00")

        # Quit option
        self.quit_item = rumps.MenuItem("Quit", callback=self.on_quit)

        self.menu = [
            self.toggle_item,
            None,              # visual separator
            self.today_item,
            None,              # visual separator
            self.quit_item,
        ]

        # ── Local state (mirrored from the server) ────────────────────────────
        self._running = False   # whether the timer is currently ticking
        self._topic   = ""      # topic of the current/most-recent session

        # ── Polling timer (fires on the main run loop — safe for UI updates) ────
        self._poll_timer = rumps.Timer(self._poll, POLL_INTERVAL)
        self._poll_timer.start()

    # ── Poll callback (called on the main thread by rumps.Timer) ─────────────

    def _poll(self, _):
        """Fetch timer status from the server and update the menu bar title.
        Called on the main thread by rumps.Timer, so UI mutations are safe."""
        try:
            resp = requests.get(f"{FLASK_URL}/api/timer/status", timeout=2)
            resp.raise_for_status()
            data = resp.json()

            self._running = data["running"]
            self._topic   = data.get("topic", "")
            elapsed       = data.get("elapsed_seconds", 0.0)
            today_total   = data.get("today_total_seconds", 0.0)

            # ── Update menu bar title ──────────────────────────────────────
            # While running: show the live elapsed time for the current session.
            # While stopped: show the total time studied today.
            if self._running:
                self.title = f"⏱  {format_seconds(elapsed)}"
                self.toggle_item.title = "⏹  Stop Timer"
            else:
                self.title = f"📚  {format_seconds(today_total)}"
                self.toggle_item.title = "▶  Start Timer"

            # Always show today's running total in the dropdown
            self.today_item.title = f"Today: {format_seconds(today_total)}"

        except requests.exceptions.ConnectionError:
            # Flask server is not reachable (not yet started, or crashed)
            self.title = "📚  Offline"
        except Exception as exc:
            # Unexpected error — log it but keep running
            print(f"[menubar_timer] Poll error: {exc}")

    # ── Actions ───────────────────────────────────────────────────────────────

    def on_toggle(self, sender):
        """Called when the user clicks the Start/Stop menu item."""
        if self._running:
            self._stop_timer()
        else:
            self._start_timer()

    def _start_timer(self):
        """Ask the user for a topic, then tell the Flask server to start."""
        # rumps.Window presents a small text-input dialog in the menu bar
        win = rumps.Window(
            title="Start Study Timer",
            message="What are you studying?",
            default_text=self._topic or "",
            ok="Start",
            cancel="Cancel",
            dimensions=(300, 22),
        )
        response = win.run()

        # response.clicked is True when the user pressed OK
        if not response.clicked:
            return  # user cancelled

        topic = (response.text or "").strip() or "Untitled"

        try:
            resp = requests.post(
                f"{FLASK_URL}/api/timer/start",
                json={"topic": topic},
                timeout=3,
            )
            resp.raise_for_status()
            self._topic = topic
        except Exception as exc:
            rumps.alert(title="Study Tracker", message=f"Could not start timer:\n{exc}")

    def _stop_timer(self):
        """Tell the Flask server to stop the timer and save the session."""
        try:
            resp = requests.post(f"{FLASK_URL}/api/timer/stop", timeout=3)
            resp.raise_for_status()
            data = resp.json()

            if data.get("saved"):
                hours = data.get("hours", 0.0)
                elapsed = data.get("elapsed_seconds", 0.0)
                # Log to terminal so there's confirmation without risking a crash
                print(f"[menubar_timer] Session saved: {format_seconds(elapsed)} ({hours:.2f} hrs)")
        except Exception as exc:
            rumps.alert(title="Study Tracker", message=f"Could not stop timer:\n{exc}")

    def on_quit(self, sender):
        """Stop the timer (if running) before quitting so no time is lost."""
        if self._running:
            try:
                requests.post(f"{FLASK_URL}/api/timer/stop", timeout=3)
            except Exception:
                pass  # best-effort — don't block the quit
        rumps.quit_application()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    StudyTimerMenuBar().run()
