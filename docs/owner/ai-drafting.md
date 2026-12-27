# Turning on AI drafting (request to quote, photo to scope)

Status: **built, off** until you set a key (2026-10-15). Everything below that needs an account,
money, or a credential is yours to do. Never paste the key into a chat, a note, or a commit.

## What it does
On a job, "Draft from a request" turns a property manager's pasted request, or up to six job photos,
into draft rate-card work per unit. The model never sees or writes prices; every item is checked
against the real packs; nothing is added until you tick it. Each draft is one paid API request
(Haiku-class model: about a cent or a few cents; photos cost more than text).

## Steps (in order)
1. **Create the key.** Anthropic Console (console.anthropic.com), sign in, add a payment method if asked,
   then API Keys, Create Key, name it `manors-bid`. Copy it once.
2. **Set a spend limit** in the Console (Billing or Limits) so a mistake cannot run up a bill.
3. **Local:** in the worktree folder, copy `.env.example` to `.env` if you have no `.env` yet (it is
   gitignored), and put the key after `BUILDERSIM_ANTHROPIC_API_KEY=`. Save.
4. **Check it is seen (free):** `flask --app webapp ai-status` should print `AI drafting: on` and
   `BUILDERSIM_ANTHROPIC_API_KEY: set`. It never prints the key.
5. **One real check (a few cents):** `flask --app webapp ai-check`, answer `y`. It sends one made-up
   request (units 204 and 205, no real address or tenant), prints the drafted items, anything left out,
   questions, and the token counts. Nothing is saved. "The API key was refused" means step 3 has a typo.
6. **Try it in the app:** open a job, "Draft from a request", paste a request or tick photos.
7. **Online (after the Render deploy):** Render dashboard, the `manors-bid` service, Environment, set
   `BUILDERSIM_ANTHROPIC_API_KEY` (the blueprint already lists it as a dashboard-only value), save, and
   redeploy. Then run `flask --app webapp ai-status` in the Render Shell.

## Turning it off
Delete the value (local `.env` or the Render dashboard) and restart. The page then says it is off and
nothing is sent. To stop billing completely, revoke the key in the Console.

## Privacy
The pasted text and picked photos go to Anthropic's API. Leave out tenant names, phone numbers, and door
codes, and do not pick photos showing people or personal papers.

## Is it accurate enough? (2026-12-26)
- **It stops when unsure.** An open question or an undecided unit size blocks "Add" until you answer it. The
  server checks this, not only the page.
- **Score it:** `flask --app webapp ai-eval` sends the 36 fictional manager messages in
  `data/draft_eval/turn_requests.json` (36 paid requests; it states the number and asks first). Try
  `--limit 5` first. It reports three numbers: right; wrong or unsure but the app would stop and ask; and
  **silently wrong**, the one that costs money.
- **The pass bar is yours to set.** For example `--bar 95` fails the command below 95% right, or if anything
  at all is silently wrong. Run it after every change to the prompt or the model.
- **Real use is recorded:** each time you add drafted work, the `draft_reviews` table keeps how many lines you
  kept, removed, or resized. It never stores the message text.
