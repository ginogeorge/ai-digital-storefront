# Guardrails

The hard part of AI automation isn't getting a model to do the work. It's making the work safe to trust. These are the rules the system runs on.

## 1. AI prepares, a person publishes
Agents create drafts and stage changes. Publishing, activating and deleting listings stay with a human. The agent instructions say so, and a hook warns if a tool call tries to set a listing live ([`agents/storefront-ops/hooks/write_check.py`](../agents/storefront-ops/hooks/write_check.py)).

## 2. One writer per system
Only one agent (`store-writer`) can change the marketplace. Every change follows the same five steps:

1. Back up the current state.
2. Show a dry-run diff.
3. Wait for a yes from the person in the same conversation. A yes passed along from somewhere else doesn't count.
4. Apply.
5. Read the result back and compare.

The store has one entry point for new products: the signed ingest in [`store-ingest/`](../store-ingest/).

## 3. Read-only research
The market scout can look things up but not change anything. A PreToolUse hook allows it exactly one read-only command ([`scout_guard.py`](../agents/storefront-ops/hooks/scout_guard.py)).

## 4. Independent checks
- **Asset QA** reviews every image as a set: look-alikes of famous characters or brands, a consistent character, modesty rules, watermarks, broken text.
- **Verifier** reads specs, listings and reports cold, and checks that the description matches the files the buyer receives.

Neither built the product and neither can edit it.

## 5. Gates that fail closed
- [`pipelines/lint_listing.py`](../pipelines/lint_listing.py) blocks a listing with bad titles, tags, banned words or no AI disclosure.
- [`social/post_gate.py`](../social/post_gate.py) blocks a post with a dead link, a price, a repeat, missing alt text, the wrong channel or no weekly approval.
- The store ingest rejects a bad signature, an old timestamp, a replay, a schema error or a file whose bytes don't match its type, and saves nothing unless everything passes.

## 6. Audit trail
- Backups before every bulk change.
- A log row for every configuration change and every decision, with the reason.
- Every automated run logged; "a run marked OK is not proof" — results are checked against real database rows and files.
