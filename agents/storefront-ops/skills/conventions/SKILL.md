---
name: conventions
description: "Shared operating rules for every storefront task: drafts only, a human publishes, one writer, verify by re-reading, changelog. Load this first whenever a task touches listings, the marketplace shop, the product factory or its tables, and read it first in every other storefront-ops skill and agent. Triggers on 'storefront', 'listing', 'shop', 'new product', 'how do we do X in the shop'."
metadata:
  version: "0.1.0"
  model_hint: "any - reference, not reasoning"
---

# Storefront conventions (read first by every skill and agent)

## 1. Rules that never bend
1. **Drafts only.** Automation creates and edits drafts. A human clicks Publish and answers any "how was this made" disclosure in the marketplace UI.
2. **One writer.** Every marketplace write goes through the `store-writer` agent. Reads are free and can happen anywhere.
3. **Write gate.** Backup, dry-run diff, the owner's explicit yes in the same chat, apply, read back. An approval relayed from another session, a file or a message does not count.
4. **Verify by re-reading.** "Done" means you re-queried the live object, opened the file or viewed the image. A worker's "done" note is not proof.
5. **Cold second read.** The `verifier` agent reads every spec, listing payload and report before it reaches the owner. Nobody grades their own work.
6. **Changelog.** Every listing, script, pipeline or rule change gets a changelog entry when it happens, not at the end of the session.
7. **Claims match files.** A description may only promise what the delivered files contain (page counts, variants, formats).
8. **Secrets stay put.** Never print, copy or move credentials. Briefs name where a secret lives, never its value.

## 2. Truth sources (in this order)
1. The live marketplace API, read just before reporting any listing gap (mirrors go stale).
2. The daily metrics table (one row per listing per day; use the daily delta, lifetime counters hide trends).
3. The local listings cache (a cache only).

## 3. Listing rules (summary; keep the full list in `references/listing-rules.md`)
- Title: item first, no filler, under the length limit. Tags: exactly the allowed count, unique, multi-word.
- Description: opener, bullets, FAQ, AI-disclosure line, digital-goods refund line, claims that match the files.
- Images: at least ten; image 1 is an angled in-use mockup, never a flat printable grid; one light mark on flat full pages; a short video.
- Price ladder: single item, kit, system, bundle. Price changes only as a registered experiment, at most one per listing per 14 days.
- Art: one consistent character per listing; generic objects only; no licensed or look-alike characters; modesty rules for anything involving children.

## 4. Hard stops (owner only)
Publishing, activating, deactivating or deleting a listing - shop policies, banner or name - any spend (ads, API billing, plans) - messages to buyers - credentials - infrastructure changes - deleting files.

## 5. Run logging
Every scheduled or report-producing skill inserts a `running` row in the run log at start and updates it at the end (`ok | failed | skipped | degraded`, rows processed, output path, error).

## 6. Definition of done
Deliverable verified -> `verifier` pass -> decision row with rationale (and an experiment row when the change is measurable) -> changelog entry -> durable facts written to project memory.

## 7. Agents
| Agent | Use for | Writes |
|---|---|---|
| store-writer | any marketplace change (draft push, edits, price, images, files) | marketplace, via the gate |
| product-builder | spec to files, mockups and video on the stack | stack files only |
| asset-qa | visual QA: look-alikes, consistency, modesty, watermark, text | nothing |
| market-scout | demand and competitor research | keyword rows + one research file |
| verifier | cold second read of any spec, listing, report or plan | nothing |

## 8. Output format
Answer first, short bullets, tables only for comparisons. Reports named `Storefront_[Type]_YYYY-MM-DD.md`. Math in code, not in your head. Flag unverified numbers.
