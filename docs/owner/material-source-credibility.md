# Owner Guide: Material Source Credibility

Status: software COMPLETE; owner manual acceptance pending. This is
the evidence model behind Price Intelligence: every candidate price
answers six questions with named evidence, never an opaque score.

## The six questions every candidate answers

WHAT IS IT? Item description plus optional identity metadata: brand,
model number, UPC, pack quantity, structured attributes. WHERE DID IT
COME FROM? The provider (your supplier CSV, your own recorded
observation, or a future live provider), with the supplier's own
reference when known. WHEN DID WE SEE IT? observed_at, with age shown,
staleness enforced, and source-declared expiry respected. WHERE IS IT
AVAILABLE? ZIP and availability when known; "unknown" when not. IS IT
ACTUALLY COMPARABLE? One of three honest levels (NOT COMPARABLE /
UNIT-PRICE COMPARABLE / LANDED-COST COMPARABLE) with the blocking
reasons printed. WHAT IS MISSING? Named gaps: delivery unresolved,
fees unresolved, availability unknown. There is deliberately no 0-100
trust score; evidence is named instead.

## Identity: never compare different things

A "2x4" is not one product. Identity metadata exists so a 2x4x96 KD
SPF stud is never silently compared with a different grade, species,
length, or pack. Cross-source matching only SUGGESTS, with a named
basis and level:

- EXACT: the supplier's own reference equals your SKU, or the UPC or
  brand+model matches an observation you already confirmed.
- STRONG: brand, unit, and pack match a confirmed observation.
- POSSIBLE: descriptions look similar (same unit); human review
  required.
- NOT MATCHED: no claim at all.

YOUR click on "Confirm link" is what makes an observation comparable;
unlinked observations never enter any comparison, and no AI ever
decides product identity.

## Supplier CSV as first-class evidence

Your CSV import remains the primary trusted source: rows validate like
manual entries, write the book with history, and now also become
accepted supplier_csv observations carrying the supplier's SKU as
their reference, the supplier name and source filename (name only,
never a local path) in the note, and the import timestamp. The
comparison view is useful TODAY, before any external provider is
connected: book price beside supplier CSV observation beside
"Lowe's: not configured / 1build: owner decision required".

## Why this price?

Every candidate can explain itself in one click: deterministic
sentences generated field-by-field from stored metadata ("This price
came from your supplier CSV import", "It was observed on ...", "It is
linked to material X via the supplier's own SKU", "Delivery is
unknown, so we can compare unit price but cannot declare the cheapest
delivered cost"). No AI writes these; every sentence maps to a field
you can inspect.

## Manual acceptance steps (owner)

1. Import a small supplier CSV; open a SKU in Price Intelligence and
   confirm the CSV candidate shows the supplier reference, filename,
   and import time, marked accepted.
2. Record an observation WITHOUT a SKU but with a brand and model;
   confirm it appears under "not yet linked" with suggestions at an
   honest level, and that it is absent from every comparison until
   you confirm the link.
3. Click "Why this price?" on any candidate and check every sentence
   against the fields on screen.
