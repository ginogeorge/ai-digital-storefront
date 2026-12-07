---
name: idea-engine
description: "Weekly product idea engine: pulls demand signals (top customer searches, marketplace insights, autocomplete, trend tools), merges the owner's open suggestions, runs each idea through the product gate, scores it 0-100 in code, stores it, and writes a shortlist of gate-passing ideas for the owner to pick from. Triggers on 'idea engine', 'new listing ideas', 'what should we build this week', 'add my idea', or the weekly schedule."
metadata:
  version: "0.1.0"
  model_hint: "Sonnet"
---

# idea-engine

Load **conventions** first. Output is a shortlist; nothing is built or pushed here.

## Steps
1. **Open the run**: insert a `running` row in the run log.
2. **Collect signals** (delegate to **market-scout**, brief: the seed topics and the gate):
   top searches from the shop's own analytics, marketplace search insights, autocomplete for each seed, one trend source, and the owner's open suggestions from the ideas table.
3. **Gate** each candidate (all must hold): enough monthly searches or a seasonal slot inside the build-ahead window; competition ratio better than the line median; fits a live product line or is a bundle; no licensed-character or look-alike risk; producible with the current art budget.
4. **Score** with a short script, never by eye. Example weights: demand 40, competition 25, fit with a live line 15, seasonality 10, production cost 10. Store score and components.
5. **Store** one row per idea (term, scores, gate result, source, status `shortlisted | rejected | parked`).
6. **Write** `outputs/Analysis/Storefront_Ideas_YYYY-MM-DD.md`: at least seven gate-passing ideas ranked, each with lead title term, 13 tag candidates, price-ladder slot and the reason it passed. Rejected ideas get one line with the failed gate.
7. **Verify**: pass the file to **verifier**; fix findings.
8. **Close the run row** and tell the owner how to pick: reply with the numbers to build; each pick starts **listing-factory**.

## Rules
Flag every number you could not source. Do not propose paid promotion. A seasonal idea needs a date: when it must be live, and therefore when the build must start.
