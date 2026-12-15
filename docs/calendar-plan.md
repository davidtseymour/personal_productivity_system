# Calendar for reviewing and logging time

**Implementation update** — Calendar now lives under Tracking at `/calendar`. Weekly Summary retains its original table and date controls. The two-entry-point proposal below is historical. Calendar supports click and drag entry, Quick Log, editing, confirmed deletion and overlap warnings. A click suggests 30 minutes, with no automatic gap detection.

### Stage 3

The weekly grid supports moving completed tasks, resizing either edge and undoing the last adjustment. The server checks for conflicting tasks and stale times before saving. Click a day heading to start a seven-day range, choose a month to jump to its first day, or use Today. The left and right arrow keys move by a week. See the [calendar instructions](../README.md#calendar) for shortcuts.

## Original recommendation

Build one week calendar and give it two entry points. Start with a **Table | Calendar** switch on Weekly Summary. Once the week view works, add an **Open in Calendar** link to a focused workspace under Tracking. Both views should support adding and editing entries. The focused workspace earns its place by giving seven columns more room and offering a single-day view.

Keep Table as the default. Preserve the existing seven-day range when switching views. The first release is for recording time already spent. A future planning feature should keep scheduled time separate from completed tasks and goal progress.

## What the user sees

| Weekly Summary | Calendar under Tracking |
| --- | --- |
| Existing date controls, plus Today and Table / Calendar | Today, previous / next, date picker, Day / Week |
| Opens on the existing reporting range | Opens on the week containing today, or the exact range passed by Weekly Summary |
| Standard sidebars, compact blocks, horizontal scrolling when needed | Wider grid with optional sidebar collapse and easy access to the running timer |
| Open in Calendar keeps the selected range | Back to Weekly Summary keeps the selected range |

Use Monday as the proposed start for **Today** and direct Calendar visits. A manually selected start date stays authoritative. Show the actual range in the header. Keep the selected date and view in the URL so reload and Back work. For example, December 14–20, 2026 maps to `/weekly_summary?start=2026-12-14&view=calendar` and `/calendar?start=2026-12-14&view=week`.

### Example workflow

1. Open the week and spot a gap on Wednesday between a meeting ending at 10:15 and lunch starting at 11:00.
2. Click the gap. **Add Task** opens with Wednesday, 10:15–11:00 already filled. A fully bounded short gap can be filled in one click. For open-ended gaps or gaps longer than two hours, suggest 30 minutes from the selected time, clipped to the next entry and the present. Keep all values editable.
3. Select a Quick Log preset or enter a new activity. Save returns to the same week and scroll position. Cancel makes no changes.
4. Click the new block to edit it. Use the existing confirmation modal for deletion. No click, selection or drag writes directly to the database.

Always offer **Add Task** as a keyboard-accessible alternative to clicking the grid. Let users change times precisely, even if the grid snaps to 15 minutes. Display overlaps side by side and warn before saving a new overlap. Allow intentional overlaps. Show the current task with a distinct outline and a Running label. Use its existing pencil editor and keep Stop and Discard in the sidebar.

## Implementation sequence

### 1. Establish a reliable read-only week

- In `src/layout/pages/weekly_summary.py` and `src/callbacks/pages/weekly_summary.py`, consolidate the duplicated queries and pivot logic into one rendering path. Let the layout create controls and an empty view container. Render only the selected view.
- Generate seven consecutive dates for the calendar, including days without entries. Leave the table and its averages unchanged in the first release. If the table later gains empty-day columns, distinguish missing readings from measured zeros before changing averages.
- Add a user-scoped interval query in `src/data_access/db.py`. Fetch one week of intersecting tasks with `start_at < window_end AND end_at > window_start`. Use midnight after the last day as the exclusive upper bound. Keep the existing date-based queries for reports.
- Extract the reusable calendar layout and date calculations into shared modules. Reuse `normalize_intervals` and `assign_tracks` from `src/logic/pages/daily_summary_timeline.py` for each day. Use the same category order and colors as Daily Summary. Preserve the original task ID and full timestamps on overnight entries.
- Use Dash HTML buttons and CSS Grid for the first version. Use sticky day headings, an hour gutter, a common time scale and a scrollable 24-hour range. Start near the first entry or the current time. Reserve a minimum day width and scroll within the grid. Provide a readable list for crowded days and short entries.
- Keep the existing sidebar card and typography conventions. Use lightly tinted category backgrounds, readable text, a subtle Today marker and visible keyboard focus. Show activity and times on blocks, with category and subcategory available on focus or hover.

**Ready when** switching views keeps the same dates, an empty week still shows seven days, and a task spanning Sunday night appears correctly on both sides of the week boundary.

### 2. Add and edit logged time

- Extract completed-task validation and save logic from `src/callbacks/pages/log_time.py` so the calendar and Log Time share the same rules. Reuse the existing inputs, activity suggestions and Quick Log presets with calendar-specific IDs.
- Use a small browser-side handler to translate a time-column click or drag into a date and time range. Pass the selection to Dash through a store. Provide the button and manual time inputs first so basic entry works without drag support.
- Reuse the task modals in `src/layout/overlays.py` and callbacks in `src/callbacks/navigation.py`. Give each displayed segment a unique component ID, including its day. Both halves of an overnight entry must edit the same original task. Scope individual reads, updates and deletes by user and task ID before exposing them through the calendar.
- Keep the open range, scroll position and form draft stable during updates. Refresh the displayed week after a successful write. The existing master refresh sends timestamps, so start with a full visible-week reload. Avoid filtering by the new date alone when an edit moves a task out of the visible week.
- Handle running tasks separately using the current task store. Update the displayed endpoint at minute precision without querying the week every second. Refresh on start, edit, stop and discard. Never create a second block when a timer stops.

**Ready when** adding the example gap takes a click, a preset and Save. Verify Cancel, edits across dates, deletion, timer transitions and failed saves without losing the draft or duplicating tasks.

### 3. Add the focused Calendar page

- Register the route in `src/callbacks/layout.py`, navigation in `src/layout/navigation.py` and callbacks in `app.py`. Reuse the week component and editor. Day view uses the same data and layout with one column.
- Provide a compact month picker for navigation. Clicking a date opens its day or containing week. Avoid squeezing task details into a month grid until there is a demonstrated need.
- Test the first version at typical laptop widths with both sidebars visible. If the week becomes cramped, prioritize the wider page and keep Weekly Summary as a direct link into that same week.

**Ready when** both entry points show identical tasks for the same range, navigation survives reload, and the user can return to the report without losing the selected week.

## Reporting rules

The weekly table currently counts a task's full saved minutes on its start date and includes time converted from daily metrics. Its primary totals also exclude Screen and Sleep. The calendar represents actual clock intervals. A 23:30–00:30 task appears as two 30-minute segments, but remains one saved record. Metrics without timestamps have no position on the grid. Keep them in the report.

Label the distinction in the UI. Omit calendar totals initially. If coverage is added later, merge overlapping intervals before measuring occupied time. Do not silently change historical reports to match coverage.

## Verification and scope

- Unit tests cover empty weeks, month and year boundaries, midnight endings, multi-day tasks, adjacent intervals, overlaps, gap defaults and future-time guards.
- Integration tests cover user isolation, editing either half of an overnight entry, moving tasks between weeks, stale edits, repeated Save clicks and timer completion.
- Browser tests cover keyboard navigation, scrolling, modal focus, Quick Log, cancel and save, narrow layouts, and selection after scrolling. Check that rendering a week uses one completed-task query.
- No new database table or calendar dependency is needed for completed entries. Defer recurring plans and external calendar sync. If scheduling becomes a priority, design planned entries and explicit completion before adding future blocks.
