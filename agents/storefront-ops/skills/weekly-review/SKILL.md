---
name: weekly-review
description: "Friday storefront review: reads the daily metrics, sales and experiment tables, grades running experiments, ranks listings by trend, surfaces fixes and the next week's plan, and queues anything that needs the owner. Read-only except its own report and run row. Triggers on 'weekly review', 'how did the shop do', 'Friday review', or the weekly schedule."
metadata:
  version: "0.1.0"
  model_hint: "Sonnet"
---

# weekly-review

Load **conventions** first. This skill reads and reports; any fix it proposes goes through **store-writer** after the owner's yes.

## Steps
1. **Open the run** row (`running`).
2. **Pull** the last 7 and previous 7 days from the metrics and sales tables (daily deltas, not lifetime counters). Re-read live listing state for anything you are about to call a problem.
3. **Compute in code**: views, visits, orders, revenue, conversion, week over week change, and per-listing trend. Rank listings: rising, flat, zero traffic.
4. **Experiments**: for each running experiment past its readout date, compute the result against its baseline and recommend keep, revert or extend. Do not change anything yourself.
5. **Fix list**: zero-traffic listings, rule violations found against `references/listing-rules.md`, stale seasonal listings. Each item has an exact proposed change, ready for a writer batch.
6. **Plan**: the next week's builds (from the idea shortlist) and any seasonal deadline inside the build-ahead window.
7. **Write** `outputs/Analysis/Storefront_WeeklyReview_YYYY-MM-DD.md`: answer first, then a tables-only appendix. Mark every unverified number.
8. **Verify** with **verifier**, fix findings, then close the run row.

## Owner queue
End the report with one list of decisions that need the owner (publish these drafts, approve this writer batch, rule changes). Park items there instead of asking one at a time.
