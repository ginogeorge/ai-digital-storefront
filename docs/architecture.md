# Architecture

## Stages

| # | Stage | What happens | In this repo |
|---|---|---|---|
| 1 | Demand research | A read-only scout pulls search volume, competition and trends; ideas are scored 0–100 (demand 30, competition 25, conversion 15, season 10, line fit 10, build cost 10) with hard rejects | `idea-engine/`, `agents/.../market-scout.md` |
| 2 | Spec | Each chosen idea becomes a JSON spec, linted before any generation cost | `pipelines/lint_listing.py` |
| 3 | Asset factory | No-AI line: SVG templates to print PDFs. AI line: image model with a reference image so a whole set shares one character. Outputs PDFs, gallery images, a short video and a contact sheet | `agents/.../product-builder.md` |
| 4 | QA | Asset-QA and verifier agents return PASS/FAIL with fixes | `agents/.../asset-qa.md`, `verifier.md` |
| 5 | Listing copy | An LLM writes titles, tags and descriptions to written rules; the lint gate re-checks | `pipelines/` |
| 6 | Publish | Marketplace: one gated writer, drafts only. Own store: signed ingest, protected downloads | `agents/.../store-writer.md`, `store-ingest/` |
| 7 | Marketing | Pins from listing images; social posts through a quality gate and a weekly approval | `social/` |
| 8 | Metrics | Nightly pull of listings and orders, a daily pulse, a weekly review that only proposes, experiments with readout dates and rollbacks | `agents/.../weekly-review` skill |

## Reference stack

- **Orchestration:** Claude Code with a plugin of skills, agents and hooks. A larger model coordinates and runs the single writer; a smaller one does research, building and checks.
- **Factory:** Python workers in Docker with a job queue, Postgres and S3-compatible storage (see [`infra/`](../infra/)).
- **Rendering:** SVG templates, a headless browser for PDFs and mockups, ffmpeg for video.
- **Store:** any web framework; the ingest and download-grant logic in [`store-ingest/`](../store-ingest/) is framework-free.
- **Social:** a self-hosted scheduler behind the gate in [`social/`](../social/).
- **Memory:** a SQL database that agents read and write through an MCP server: ideas, keywords, listings, runs, decisions, experiments.
