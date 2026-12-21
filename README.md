# Productivity System — time logging + daily metrics (Dash)

A personal productivity system built in Dash for logging time, tracking daily metrics, and reviewing summaries/trends.

## What this is
This project is a lightweight Dash app that supports:
- **Time logging** (tasks with category / subcategory / activity / notes)
- **Daily metrics** (entered as numeric values; some can be converted to minutes for time accounting)
- **Daily / weekly summaries** and basic trend views

It’s designed around a simple idea: keep the UI fast, keep the data model explicit, and make it easy to extend.

## Home and screen budget

Open **Home → Customize** to choose Screen budget, Progress, Productivity score
and any of your Daily Metrics or activity categories. New definitions appear as choices
automatically. Select the ones you want and click **Save**. Selections are
saved per user. Renaming a metric keeps its selection when its key stays
the same. Duration cards show decimal hours. Other cards use the configured
units, even when a metric also contributes minutes to a category.

**Progress** compares decimal hours through the current local time. The
card updates every minute, includes the running task and remembers the view
for each user in this browser. Bars show actual hours, markers show the
average, and Diff is actual hours minus the average.

- **Today** (default) compares time since midnight with the previous four
  weeks of weekdays or weekend days, matching today.
- **Week to date** compares Monday through now with the same window in each
  of the previous four weeks. For example, at noon on Wednesday, each window
  covers all of Monday and Tuesday and Wednesday through noon. Completed days
  include full Daily Metrics and any legacy tasks with only a duration.

The benchmark averages windows with at least one eligible record and requires
two such days or weeks. A partially logged week contributes its recorded
hours. A day with only later timed tasks counts as zero so far.

Progress counts overlapping activities separately. Productivity excludes
Sleep and Screen. Sleep always counts in full on the wake-up date for timed
entries or the recorded date for durations and metrics. Other timed tasks
split at midnight. For the final, partial day, legacy duration-only tasks outside
Sleep are excluded. Daily Metrics that convert to minutes count in full today
and are prorated on the corresponding historical day (50% at noon).

Under **Category cards**, select categories to chart their daily totals in
decimal hours using their saved colors. The totals include tasks and converted
metrics, just like Today’s Summary. A logged day without time in a selected
category counts as zero. Display choices do not change the screen budget.

Home charts show a smoothed seven-day moving average. The bold value is the
average of recorded daily values over the selected period. Use **7D**, **14D**,
**1M** or **1Y** on any chart to change the saved period for all Home charts.
Customize also offers 28 completed days (the default) and all time.
Zero readings for resting heart rate and sleep score are treated as missing.
Other metrics retain recorded zeros. Unlogged days appear as gaps.

Productivity score shows daily totals in decimal hours, excluding Sleep and
Screen regardless of budget settings. Days with only Sleep or Screen count
as 0.00 productive hours.

Edit the screen budget and its categories in Customize. Each user's first
visit sets the start date.
By default, every four minutes from the sidebar's productive categories earn
one minute. The opening balance is zero. Overlapping productive entries still
count in full. The budget uses completed tasks and minute-convertible daily
metrics, including all sources in Screen. Add new categories in Customize.

Each day carries forward the previous balance plus earned time minus usage.
The positive balance is capped at 600 minutes after that calculation. Debt
has no floor, with a warning at −180 minutes. The app replays the selected
period on load or refresh, including edits and settings changes.

Overlapping timed screen tasks on the same log date count once. Within a
category and named subcategory, the larger of task minutes and summed daily
metrics counts. Separate metrics are additive because totals have no session
timestamps. The budget uses logged usage only. Days without screen records
count as zero usage. Adding or editing an entry recalculates that day’s
balance and all subsequent balances.
Days without productive records earn no credit.

The database role needs permission to create `home_settings` on first use.

## Timing a task

Completed tasks require a start and end time. Enter both, or enter either
time and a positive duration to calculate the other. Use Daily Metrics for
daily totals without a time range. Older tasks with missing times can still
be viewed. Supply the missing timing information when editing them.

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
