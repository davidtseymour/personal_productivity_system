# Productivity System — time logging + daily metrics (Dash)

A personal productivity system built in Dash for logging time, tracking daily metrics, and reviewing summaries/trends.

## What this is
This project is a lightweight Dash app that supports:
- **Time logging** (tasks with category / subcategory / activity / notes)
- **Daily metrics** (entered as numeric values; some can be converted to minutes for time accounting)
- **Daily / weekly summaries** and basic trend views

It’s designed around a simple idea: keep the UI fast, keep the data model explicit, and make it easy to extend.

## Timing a task

On Log Time, choose a Quick Log preset or enter a category, subcategory and activity.
Leave the end time and duration empty. Click **Start Task** to begin now, or supply
a start date and time to include work already underway. Notes carry over when you stop.

The sidebar shows the running task across pages. Use the **pencil** to edit its
category, subcategory, activity, notes or start time while the timer runs. Saving
preserves the exact start unless you change the date or time. The **Stop** icon
saves the updated task to the task log.
**Discard** asks for confirmation and removes the timer without logging time.
You can still use **Save Task** to enter completed work while a timer runs.
If you started or stopped the task in another tab, refresh the sidebar to sync it.

The app creates the PostgreSQL table `current_tasks` on first use. Its primary key
allows one timer per user. Only completed tasks enter analytics. The app keeps
the actual start and stop timestamps, rounds elapsed time to the nearest minute
(minimum one minute), and assigns overnight tasks to the start date.

## Current status
- Core app and UI are in place.
- The repository is intentionally **sanitized** (no personal data, no credentials).
- Database initialization is currently excluded in the public version.

## Tech stack
- Python
- Dash (+ dash-bootstrap-components)
- pandas / numpy / scipy
- SQLAlchemy + psycopg2
- python-dotenv

## Repo structure (high level)
- `app.py` — Dash app entry point
- `src/`
  - `callbacks/` — Dash callbacks
  - `layout/` — UI layout components and pages
  - `logic/` — page/business logic
  - `helpers/` — validation + adapters
  - `data_access/` — database access layer

## Running locally
This repo assumes a local Python environment and a Postgres database.

### 1) Create a virtual environment
```bash
python -m venv .venv
source .venv/bin/activate
```

### 2) Install dependencies
```bash
pip install -r requirements.txt
```

### 3) Set environment variables
Create a `.env` file (not committed) with:
- `DB_USER`
- `DB_PASSWORD`
- `DB_HOST`
- `DB_PORT`
- `DB_NAME`

### 4) Run the app
```bash
python app.py
```

## Category colors

In **Settings → Edit Categories**, click a swatch to choose one of the ten
default colors or a custom color. Choose **Save** to apply your changes. Custom colors stay with the category when you rename it.
Calendar and the Daily Summary timeline use a lighter tint of the same color.
The first category save on an older database adds a nullable `color` column
to `user_categories`.

## Calendar

Open **Tracking → Calendar** for a week of timed tasks, starting on
Monday. **Last Week** shows the previous Monday through Sunday. **Last 7 Days**
ends yesterday. Choose a custom start date or click a day heading to start
a seven-day range there. The month picker jumps to the first of the selected
month. Use the left and right arrow keys to move by seven days, or press
**T** for **Today**.

Click an empty slot for a 30-minute entry, drag up or down within one day to
select a range in 15-minute increments, or use **Add Task**. You can fine-tune
the times and choose a Quick Log preset before saving. Entries must end by now.
If another task overlaps, review the warning and choose **Save Anyway** to keep both.

To start a timer, turn on **In progress** in **Add Task**. Leave today's
start time blank to start now, or set the time you began. Selecting a slot
on the grid keeps its start time. Choose **Start Task** and use the sidebar
to edit, stop or discard the timer. Only one timer can run at a time.

Drag a completed task to move it to another time or day. Drag its top or
bottom edge to change the start or end. Drops snap to 15-minute increments
and save immediately unless there is an overlap. Press **Escape** during a
drag to cancel. **Undo** (Ctrl+Z or Cmd+Z) reverses the last move or resize
while the calendar is open.

Click a block to edit it or delete it with confirmation. Both parts of an
overnight entry open the same task. A dashed outline marks a running task.
Click it to edit the timer without stopping it. Weekly Summary remains under Analytics.

## Daily Summary

Daily Summary ranks categories by time on the selected day. Each category
shows its share of the daily total and all subcategory durations underneath.
Totals include converted metrics and exclude Sleep. The selected date stays in place
when you navigate away and back.

The timeline defaults to 06:00–22:00. It expands to include earlier or
later tasks with 30 minutes of padding, bounded by midnight on either side.
A dashed black line marks the current time on today’s timeline.
It uses the same editor as Calendar. Click a block to
edit or delete it, or click an empty space to add a task. Drag across empty
time to select a range. Drag a block to move it or its edges to resize in
15-minute increments. **Undo** reverses the last move or resize. Use **Zoom**
for short entries. Overlapping tasks have separate rows and a dashed outline
marks a running task.

## Patterns & Trends

The ranked table shows each category's share of the displayed total, logged hours,
and weekly average. Select a row to see its subcategories and highlight its trend.
Choose **All categories** to restore the comparison.

Totals include tasks and converted metrics. Weekly averages divide the selected
total by days with entries and multiply by seven. The history chart shows
smoothed daily averages by category.
