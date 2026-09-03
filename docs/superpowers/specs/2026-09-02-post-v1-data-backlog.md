# Post-V1 Data Improvement Backlog (2026-09-02)

Verified state and honest gaps for the data layer. Nothing here is
implemented speculatively; unknowns remain named gaps per the trust
rules. All items wait until after V1 merge unless the owner says
otherwise.

1. **ZIP to CBSA mapping completion.** The demo wage area (97201)
   works; nationwide coverage needs a sourced ZIP-to-CBSA dataset
   (HUD-USPS crosswalk is the natural candidate). Until then,
   unmapped ZIPs must keep producing named wage gaps, never a guessed
   metro. No mappings were fabricated.
2. **Productivity tuning from actuals.** The actuals boundary and
   estimate-vs-actual comparison exist and are honest. Once enough
   REAL recorded actuals accumulate, per-assembly productivity rates
   can be tuned from evidence; tuning from fewer than a handful of
   real jobs would be inventing numbers, so it waits.
3. **Live material pricing provider.** UPDATE 2026-09-03: the software
   foundation now exists (observation table, comparison engine,
   provider boundary, admin surface; see
   2026-09-03-price-intelligence-foundation.md). What remains is purely
   owner-gated: Lowe's onboarding, the 1build decision, or neither.
   Original note: Supplier CSV import is live and
   tested (500-row cap, per-row errors, backup-first; re-verified in
   the current suite). 1build remains OWNER DECISION REQUIRED (paid).
   No retailer scraping exists anywhere, verified by review; the
   price intelligence spec still rules it NOT SUITABLE.
4. **Tableau / external BI.** Blocked on durable actuals volume; the
   export boundary and data dictionary are the prepared foundation.

Best-price logic status: landed-cost model with named gaps, unchanged
and green in the current suite. Nothing in this backlog may weaken
"never invent a number".
