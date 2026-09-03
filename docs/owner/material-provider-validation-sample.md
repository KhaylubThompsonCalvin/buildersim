# Owner Plan: Controlled Material Validation Sample

Status: PLAN ONLY. No real prices were fetched; nothing below is a
provider SKU or a provider price. These are YOUR existing price book
materials, chosen to stress product-identity logic in different ways
when the first real provider is validated.

For every sample: query the provider for the material at your ZIP,
inspect the normalized candidate and raw evidence, confirm or refuse
the link, and note what matched and what disqualified.

| # | BuilderSim SKU | Description | UOM | Identity that must match | What disqualifies a comparison |
|---|---|---|---|---|---|
| 1 | 2X4-STUD | 2x4x8 SPF stud | ea | dimensions 2x4x8, species/grade class (SPF), each | different length (92 5/8 vs 96), different species/grade, bundle/pack pricing |
| 2 | 2X4-PLATE | 2x4 SPF plate | lf | 2x4 SPF sold per linear foot | per-each or per-bundle pricing without a verified lf basis |
| 3 | FORM-2X8 | 2x8 form lumber | lf | 2x8 dimension, per linear foot | different dimension, treated vs untreated ambiguity |
| 4 | NAILS-16D | 16d framing nails | box | 16d size AND the box quantity (pack must be known) | unknown pack size, per-pound vs per-box ambiguity |
| 5 | CONC-3000 | Ready mix 3000 psi | cy | 3000 psi mix, per cubic yard | bagged concrete (per bag), different psi rating |
| 6 | GRAVEL-BASE | Crushed base rock | cy | base/crushed classification, per cubic yard | per-ton pricing (no verified cy conversion exists) |
| 7 | REBAR-4 | #4 rebar 20 ft | ea | #4 gauge AND 20 ft length | different length sticks, per-pound pricing |
| 8 | VAPOR-6 | 6 mil vapor barrier | sf | 6 mil thickness, per square foot basis | per-roll pricing without known roll coverage |
| 9 | FORM-STAKE | Form stakes | ea | stake type, each | bundle pricing, steel vs wood ambiguity |

Notes:

- Supplier CSV availability: all nine SKUs exist in your book (supplier
  Golden); import a fresh supplier CSV quote for a few of them first so
  the three-way comparison (book / CSV / external) has real contractor
  evidence to stand beside.
- Units are the sharpest trap in this set on purpose: lf, cy, box, sf
  against retail per-each habits. Anything the provider returns in an
  unrecognized unit stays verbatim with a warning and NOT COMPARABLE,
  which is correct behavior, not a failure.
- Electrical and plumbing items are not in the current book, so they
  are deliberately absent here; add them to the sample only if you add
  them to the book first (never invent SKUs that pretend to be
  provider SKUs).
