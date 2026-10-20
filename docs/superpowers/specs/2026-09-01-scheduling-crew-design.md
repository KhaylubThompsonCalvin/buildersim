# Scheduling and Crew Workflow: Design Spec

Dated 2026-09-01. The required v1 scheduling foundation, built FROM
persisted jobs. Explicitly out of scope: payroll, accounting, employee
surveillance, route optimization, and notifications.

## Domain model

- **crew_members**: the people you schedule. Name, trade, optional SOC
  code (so completed work can be recorded against the same labor codes
  the estimate used), notes, active flag. Deactivating hides a member
  from new assignments without erasing history.
- **schedule_blocks**: one unit of planned work. A job, an optional link
  to a specific work item (which links onward to its field steps), a work
  date, optional start/end times (both or neither; an untimed block is
  "that day"), status (planned, started, completed, cancelled), notes.
  PLANNED time and ACTUAL time are distinct columns: marking a block
  started/completed records actual timestamps and never rewrites the
  plan.
- **schedule_assignments**: which crew members a block is assigned to
  (many-to-many, unique per pair).

## Rules

1. **Planned is not actual.** The plan (work_date, start_time, end_time)
   is never mutated by starting or completing; actual_started_at and
   actual_completed_at are recorded when a human marks them. Elapsed
   time is displayed as information only: actual labor HOURS enter the
   existing actuals boundary only when a human records them there.
   Durations are never invented from timestamps.
2. **Conflicts warn, they do not block.** Two blocks conflict when they
   share a crew member and a date and their times overlap (an untimed
   block conflicts with anything that day). Double-booking is sometimes
   deliberate on a job site, so the system names conflicts loudly at
   creation and on the schedule view but leaves the decision to the
   human: the same philosophy as stale prices (flag, do not forbid).
3. **Status moves forward**: planned to started to completed, or to
   cancelled from planned/started. No transition edits history.
4. **Admin only.** End users never see scheduling. GET renders only.

## Surfaces

- `/admin/crews`: list, add, deactivate/reactivate crew members.
- `/schedule`: week view (7 day columns, blocks with job, crew chips,
  status, conflict marks), navigable by week.
- `/jobs/<slug>/schedule`: the job's blocks plus the creation form
  (date, times, crew checkboxes, optional work item, notes) with
  conflict warnings on the result; block actions (start, complete,
  cancel, reschedule) as explicit POSTs.
- The estimate page links to Schedule; a block linked to a work item
  links to that job's field steps.

## Acceptance

Covered by tests and the v1 Playwright pass: crew CRUD; block creation
and validation; conflict detection (overlap, all-day, and the negative
case); reschedule; status transitions recording actual timestamps while
planned times stay untouched; explicit actual-hours recording through
the existing actuals flow; end-user denial; restart persistence.
