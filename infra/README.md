# Factory infrastructure

A small Docker Compose stack for the product factory behind an AI-assisted storefront. It runs on **any Docker host**: a laptop, a home server, a VPS. No cloud account needed.

## Services

| Service | What it does |
|---|---|
| `worker` | Your pipeline code. Builds printable files, images and video from a spec, runs the listing linter, and talks to the marketplace through the `store-writer` gate. Backups and dry-runs live in its `/app/cache` volume so they survive container recreation. You supply the image (`WORKER_IMAGE`). |
| `postgres` | System of record: listings cache, daily metrics, ideas, experiments, run log, changelog. |
| `redis` | Job queue and short-lived locks for the worker. |
| `minio` | S3-compatible storage for generated files and images. The console is on port 9001. |
| `scheduler` (optional) | Social scheduler (Postiz) for distribution posts. Needs its own Postgres, Redis, Temporal and Elasticsearch, all included under the `scheduler` profile. Check the upstream compose file for current versions before using it. |

## Run it

```sh
cd infra
cp .env.example .env            # fill in the values
docker compose -f docker-compose.example.yml up -d
docker compose -f docker-compose.example.yml --profile scheduler up -d   # optional scheduler
```

Compose refuses to start if a required secret (`POSTGRES_PASSWORD`, `MINIO_ROOT_*`, and the scheduler secrets when enabled) is empty.

## Security defaults

- All published ports bind to `127.0.0.1`. Use a reverse proxy with TLS for remote access.
- Secrets live only in `.env`, which must stay out of version control (the repo `.gitignore` covers it).
- The scheduler ships with registration disabled; create your account before turning that on.
- Marketplace credentials are read by the worker only. Agents never see their values.

## Backups

`backup.example.sh` dumps the database nightly (gzip, owner-only permissions), checks the dump is not empty, and prunes old files. Copy it to `backup.sh`, schedule it with cron, and test a restore occasionally. Volumes (`worker-cache`, `minio-data`) need their own snapshot or sync if the files matter to you.
