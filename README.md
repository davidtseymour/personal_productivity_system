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

