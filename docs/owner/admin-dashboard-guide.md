# Owner Guide: The Admin Dashboard and Journey

Status: software COMPLETE; owner manual acceptance pending.

## The idea: powerful underneath, simple on top

The dashboard (Today) is an at-a-glance ACTION surface, not a metrics
museum. It answers one question: WHAT NEEDS MY ATTENTION? Everything
deeper lives one click away, and difficult concepts explain themselves
in place through small "What does this mean?" disclosures (the
plain-language contextual help system).

## What Today shows, and why each line is honest

- The header counts: active jobs and numbers still needing a source
  (real engine gap counts, never invented).
- NEXT ACTIONS, each rendered ONLY when its real count is nonzero:
  work blocks scheduled today (from schedule_blocks), customer
  messages awaiting your reply (threads whose newest message was
  written by the customer), and prices past their staleness window
  (computed by the same eligibility rules pricing uses). Each has a
  direct link: Open schedule, Open communications, Review prices.
- NEEDS ATTENTION: estimates that are cost-only or carry unresolved
  gaps, linking straight into the estimate.
- Recent jobs and + New job.
- While you have fewer than three jobs, a one-line journey strip shows
  the flow: Customer > Job > Measure > Estimate > Proposal > Schedule >
  Do the work > Actuals > Analytics. Price Intelligence supports
  Estimate; Messages connect you and the customer.

Nothing was removed from the product; the Admin page remains the full
launcher (now including Price Intelligence), and analytics, database
tools, and diagnostics all remain where they were: available, not
dominant.

## Plain-language contextual help (what you call caveman mode)

A small reusable disclosure appears beside hard concepts. Product
labels stay professional ("What does this mean?", "Why this price?").
Terms now explained in place, with copy drawn from how the code
actually behaves:

- Needs attention / unresolved: BuilderSim is missing information and
  will not pretend the value is zero.
- Confidence (Price book): confirmed means we know where the value
  came from and when; seed is starter data that never enters totals.
- Sealed estimate (Revisions): frozen; book changes never silently
  change what the customer saw; Reprice is explicit and makes a NEW
  revision.
- Margin / markup (Estimate): the part of the sale price left after
  estimated costs, and the same money expressed on top of cost.
- Lowest observed unit price (Price Intelligence): cheapest comparable
  unit, explicitly not a delivered-cost claim.
- Landed cost (Price Intelligence): item price plus the KNOWN cost to
  get it to the job; exists only when every number is known.
- Why this price? (each candidate): deterministic evidence sentences
  built from stored fields, never from an AI.

## Manual acceptance steps (owner)

1. Open Today with a scheduled block, a customer message you have not
   answered, and an old price in the book: all three action lines
   appear with working links; reply to the message and the line
   disappears on refresh.
2. Click each "What does this mean?" on Today, Price book, a
   Revisions page, an Estimate roll-up, and Price Intelligence; the
   text should read like plain English and match what the screen does.
3. With fewer than three jobs, confirm the journey strip shows; with
   more, confirm it stays out of the way.
