# AI Digital Storefront

[![tests](https://github.com/ginogeorge/ai-digital-storefront/actions/workflows/tests.yml/badge.svg)](https://github.com/ginogeorge/ai-digital-storefront/actions/workflows/tests.yml) ![license](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-blue) ![commercial license](https://img.shields.io/badge/commercial%20license-available-green)

A template for running a digital-products business with AI agents: demand research, product generation, quality checks, listing copy, a store with signed product ingest and protected downloads, and gated social posting. A human approves anything the public sees.

It is the open, generic version of a system I run for a small printable-products shop ([SensorySketchHub](https://sensorysketchhub.com)). The full story, with what worked and what broke, is in the write-up: **[How I Built an AI-Run Digital Storefront](https://ginojohn.com/ai-automated-digital-storefront)**.

```mermaid
flowchart LR
    A[Idea engine<br/>search data + scoring] --> B[Spec<br/>JSON + lint gate]
    B --> C[Asset factory<br/>SVG / image model]
    C --> D[QA agents<br/>look-alikes, consistency]
    D --> E[Listing copy<br/>LLM + lint gate]
    E --> F{Human approves}
    F --> G[Marketplace<br/>one gated writer]
    F --> H[Own store<br/>signed ingest]
    G --> I[Marketing<br/>pins + social gate]
    H --> I
    I --> J[Metrics<br/>daily pulse, weekly review]
    J --> A
```

## What's in the repo

| Folder | What it shows | Run the tests |
|---|---|---|
| [`idea-engine/`](idea-engine/) | Weighted 0–100 scoring of product ideas from search data, with hard rejects (IP look-alikes, safety) | `python -m unittest discover -s idea-engine -p "test_*.py"` |
| [`pipelines/`](pipelines/) | Listing lint gate: titles, tags, banned words, AI disclosure, price ladder | `python -m unittest discover -s pipelines -p "test_*.py"` |
| [`social/`](social/) | Social post quality gate: live link, no prices, alt text, no repeats, daily caps, weekly approval | `python -m unittest discover -s social -p "test_*.py"` |
| [`store-ingest/`](store-ingest/) | TypeScript: HMAC-signed product ingest, idempotency, file-type sniffing, all-or-nothing save, expiring download grants | `cd store-ingest && npm test` |
| [`agents/`](agents/) | A Claude Code plugin: skills, specialist agents and hooks, with one gated writer and read-only research | `python -m unittest discover -s agents/storefront-ops/tests -p "test_*.py"` |
| [`infra/`](infra/) | Docker Compose example for the factory stack and a backup script | — |
| [`docs/`](docs/) | Architecture, guardrails and lessons | — |

Python parts use only the standard library (3.11+). The TypeScript part runs directly on Node 24 with no dependencies.

## Design principles

1. **AI prepares, a person publishes.** Agents create drafts; nothing goes live without a human click.
2. **One writer per system.** Exactly one agent may change the marketplace; exactly one signed path adds products to the store.
3. **Checks by someone who didn't do the work.** QA and verifier agents can read, not edit, and return PASS or FAIL.
4. **Gates fail closed.** If the lint, QA or social gate isn't sure, nothing ships.
5. **Everything is logged.** Runs, decisions and config changes go to a database, and a run marked OK is checked against real rows and files.

More in [docs/guardrails.md](docs/guardrails.md).

## Status

This is a reference template, not a drop-in product: storage, marketplace and scheduler clients are interfaces with in-memory test doubles. Swap in your own.

## Use at your own risk

This is sample code for learning and reference. It is provided as is, with no warranty of any kind (see [LICENSE](LICENSE)), and it is not legal, tax, financial or other professional advice. You are responsible for how you use it, for testing it before anything goes live, and for following the rules of every platform you connect it to (marketplaces, payment providers, AI and social media services).

## About

Built by **Gino John**: program and operations leader who designs AI automation for real businesses. [ginojohn.com](https://ginojohn.com) · [Get in touch](https://ginojohn.com/contact)

## License

Dual licensed:

- **Free** for personal use, study, research, hobby projects and noncommercial organizations, under the [PolyForm Noncommercial License 1.0.0](LICENSE).
- **Commercial use** (inside a business, as a paid or hosted service, in client work, or resold) needs a commercial license from me. See [COMMERCIAL-LICENSE.md](COMMERCIAL-LICENSE.md) or [get in touch](https://ginojohn.com/contact).

Versions up to and including commit `7bf533c` (2026-12-07) were released under the MIT License, and copies of those versions keep MIT terms.
