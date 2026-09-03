# Owner Runbook: 1build Onboarding and Controlled Validation

Status: software READY (validation harness, ingestion pipeline, raw
evidence, honest failure states, all tested with synthetic data). Live
validation is OWNER DECISION/CREDENTIAL REQUIRED. Nothing runs against
the real 1build until you provide a key, and even then nothing can
change your Price Book without your explicit Accept.

## What 1build would add, and why we are testing first

Location-aware market rates for materials beside your own supplier CSV
evidence and Price Book. The trial exists to answer one question with
evidence: does this data identify products well enough, freshly
enough, and locally enough to be worth paying for? The decision
framework lives in the readiness spec
(docs/superpowers/specs/2026-09-03-1build-provider-readiness.md).

## What you must obtain (only you can)

1. A 1build account and whatever plan/trial they currently offer
   (check pricing yourself before committing; do not let anything
   auto-upgrade).
2. An EXTERNAL (backend) API key. Not an embedded/widget key: backend
   keys stay server-side and keep full traceability.

## Where the key goes (never into chat, Claude, or Git)

Copy it from the 1build dashboard DIRECTLY into your local `.env`:

```
BUILDERSIM_1BUILD_API_KEY=   (paste locally, value never leaves .env)
```

That is the only variable name the software reads for 1build. Verify
safety first: `git check-ignore .env` must say it is ignored.

## Verify status, then validate a small sample

1. Start the app, open Price Intelligence, then Provider validation.
   The health panel should show 1build as configured (name only,
   never the value).
2. IMPORTANT: at first onboarding the live request layer must be
   finished against the real docs (the field map in
   webapp/services/provider_ingest.py is the single place to correct;
   everything downstream is already built and tested). Until then the
   harness will say so honestly rather than guess.
3. Run the controlled sample
   (docs/owner/material-provider-validation-sample.md): one material
   at a time, your ZIP, small result sets.

## What to inspect on each result

- The normalized candidate: description, unit, price, identity fields.
- Raw source evidence (sanitized) and its fingerprint.
- Named gaps: delivery, fees, availability.
- Match suggestions: confirm a link ONLY when you believe the product
  is the same thing; your click is the identity decision.
- The side-by-side: Price Book vs supplier CSV vs the candidate, and
  the Source disagreement explanation when they differ.

## What counts as success / as a mismatch

SUCCESS: the product is identifiable (brand/model/UPC or unambiguous
description), the unit matches or is honestly kept verbatim, the price
carries location context, and the comparison tells you something your
supplier CSV did not. MISMATCH: vague identity, wrong or ambiguous
units, prices without location, or candidates that keep landing as NOT
COMPARABLE; those are evidence for the DO-NOT-ADOPT side, and the raw
evidence snapshot lets us debug any normalization error.

## Stopping without accepting anything

You can stop at any point: unlinked and unaccepted observations affect
nothing. Do not press Accept into Price Book during evaluation unless
you deliberately want that price; sealed estimates never change either
way.

## Revoking

Revoke the key in the 1build dashboard, remove the line from `.env`,
and the provider returns to Not configured. Observations already
recorded remain as historical evidence with their provenance.
