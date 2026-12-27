# Next session

Paused by the owner on 2026-12-27. Read `CURRENT_STATE.md`, then check `git status` and https://manors.ai/healthz.

## Owner
1. Describe how manors.ai should work: what feels wrong or missing. A plan comes before any build.
2. On a real phone: open Today, a job, and "Quote from a text" (the add bar should sit on the tab bar).
3. Run `flask --app webapp ai-eval` and set the pass bar.
4. List anything else that looks wrong after logging in.

## Development, in order
0. Include `fix/app-domain` in the next update. Pushing a `render.yaml` change to `feat/brother-pilot` may deploy by itself.
1. Fix whatever `ai-eval` shows as silently wrong.
2. Show the `draft_reviews` totals on Reports once there are real drafts.
3. Make the wide price book and "Where the numbers come from" tables fit a phone, like the job page
   (today they scroll sideways inside their own box).
4. Regenerate `docs/database/schema.md`; it is missing the newer tables.
5. Remove the merged worktrees, after the owner agrees.
