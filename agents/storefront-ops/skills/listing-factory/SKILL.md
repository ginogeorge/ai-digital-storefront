---
name: listing-factory
description: "End-to-end new listing: demand check, spec, build, visual QA, lint and checklist, draft push through the writer gate, then post-publish logging. Use for 'new listing', 'build a product', 'make a [topic] planner / chart / card set / bundle', 'next product'. Orchestrates market-scout, product-builder, asset-qa, verifier and store-writer."
metadata:
  version: "0.1.0"
  model_hint: "Opus"
---

# listing-factory

Load **conventions** and `references/listing-rules.md` first. Set up a task list: this job has stages and each one ends with a check. Cadence is set by the owner (for example three listings a week), picked from the **idea-engine** shortlist.

## Stage 0 - Pick (skip if the owner named a product that already passes the gate)
Gate: enough demand for the lead term or a seasonal slot - competition ratio better than the line median - fits a live line or is a bundle - no look-alike risk. Delegate to **market-scout**.

## Stage 1 - Spec
Write the spec JSON: sku, title, 13 tags, price on the ladder, description (structure in the listing rules, including the AI-disclosure line), section, features, pages or items, art style keyword, and a generic character description if any. Run the listing linter on it. **verifier** reads the spec before any image spend.

## Stage 2 - Build
Delegate to **product-builder** (brief: spec path, pipeline, art budget). If the image provider is out of credit, it falls back to vector or cached art and says so. Outputs: files within the marketplace limit, gallery images per the ladder, a short video, a contact sheet and a build log.

## Stage 3 - QA (both must pass)
- **asset-qa** on the contact sheet, hero, three gallery images and two rendered pages.
- **verifier** on title, tags, description, images, files, and description-versus-files truth.
Fix and re-run until both say OK. Never skip on a "small" listing.

## Stage 4 - Draft push (the gate)
Hand to **store-writer**: backup, dry-run payload, the owner's yes in this chat, create the **draft**, upload files, images and video, read it back. Report the draft id plus a short publish checklist for the owner: tick the AI-generation disclosure, glance at image 1, click Publish, then say "published".

## Stage 5 - After the owner publishes
1. Create the distribution pack (social pins or posts) within 48 hours.
2. Register an experiment row: kind `launch`, readout date +30 days, baseline views 0.
3. Log: decision row (why this product), changelog entry, a short project-memory entry, close the task.

## Bundles
When a line has five or more live singles: merge the files per variant (within the file limit), price at a fraction of the singles' sum, and cross-link the bundle in every single's description (one writer batch).
