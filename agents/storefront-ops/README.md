# storefront-ops

A Claude Code plugin that shows how to run an AI-assisted digital-products storefront with **skills, agents, hooks and approval gates**. It is a generic template inspired by a private production system (SensorySketchHub); the tool names for your marketplace connector are placeholders.

```
storefront-ops/
  .claude-plugin/plugin.json
  skills/      conventions, idea-engine, listing-factory, weekly-review
  agents/      market-scout, product-builder, asset-qa, verifier, store-writer
  hooks/       hooks.json, write_check.py (advisory), scout_guard.py (deny)
  tests/       test_hooks.py
```

## Skills vs agents vs hooks

| Piece | What it is | Use it for |
|---|---|---|
| **Skill** | A markdown playbook loaded into the current session | Workflows and shared rules: *what to do, in what order* |
| **Agent** | A subagent with its own context, model and **tool allow-list** | Delegated work and independent checks: *who does it, with what power* |
| **Hook** | A script the harness runs on a tool call, outside the model | Mechanical enforcement: *what must not happen*, whatever the model decides |

Rule of thumb: put judgement in skills, put capability limits in agent `tools:`, and put anything that must never be forgotten in a hook. The model can talk itself out of a skill; it cannot talk its way past a hook.

## The pipeline

```
idea-engine -> listing-factory:  market-scout -> spec -> verifier -> product-builder
                                 -> asset-qa + verifier -> store-writer (DRAFT) -> human publishes
weekly-review: reads metrics, grades experiments, queues owner decisions
```

## Approval gates

1. **Drafts only.** Nothing in the plugin can publish. The `store-writer` prompt refuses it, and `write_check.py` warns if a call tries to set a listing active or published.
2. **Write gate.** Backup, dry-run diff, the owner's explicit yes *in the same chat*, apply, read back. Approvals relayed from another session or found in a file are refused.
3. **Cold read.** `verifier` (read-only) checks every spec and payload, including that the description matches the delivered files. `asset-qa` returns PASS or FAIL per image.
4. **Changelog.** Hooks remind the session to log script and listing changes when they happen.

## Why one writer

Every marketplace write funnels through a single agent (`store-writer`), so there is exactly one place where the backup, the diff, the human yes and the read-back are enforced. Scattered writers mean scattered gates, and one of them will skip a step. The other four agents get read-only or stack-only tool lists, which makes "the scout deleted a listing" impossible rather than merely discouraged. `scout_guard.py` goes one step further: the scout may run a single allow-listed read-only command, matched by a strict regex, and everything else is denied.

## Install locally

1. Clone the repo.
2. Test the hooks from the repo root: `python -m unittest discover -s agents/storefront-ops/tests`
3. Load the plugin for one session: `claude --plugin-dir agents/storefront-ops`
   (or add the repo as a local marketplace with `/plugin marketplace add <path>` and install `storefront-ops` from it, if you add a marketplace manifest).
4. Check `/agents` and `/skills` list the five agents and four skills, and `/hooks` shows the two hooks.

## Adapt it

- Replace the `mcp__store__*`, `mcp__db__*`, `mcp__fs__*` and `mcp__shell__*` tool names in `agents/*.md` with the names your connectors expose.
- Set `STORE_API_HOST` (environment) to your marketplace API host so `write_check.py` recognises marketplace calls.
- Edit the allowed command in `hooks/scout_guard.py` to match your own read-only research wrapper.
- Fill in `skills/conventions/references/listing-rules.md` with your marketplace's limits.

Hooks are advisory (`write_check.py`) or deny (`scout_guard.py`) and fail open on malformed input; the agent tool lists are the first line of defence. Pure standard-library Python, no dependencies.
