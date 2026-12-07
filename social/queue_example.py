#!/usr/bin/env python3
"""Dry-run-first scheduling of social posts against a generic scheduler API.

Flow: load posts -> run the quality gate (post_gate.py) -> queue only the posts that pass.

* The default is a DRY RUN: the gate runs and a report is printed, nothing is sent.
* ``--apply`` really schedules, and it needs ``--base-url`` and an API key in the environment.
* Without ``--base-url`` an in-memory ``DemoScheduler`` answers every lookup, so the example
  runs offline. ``HttpScheduler`` shows the shape of a real client against placeholder URLs
  (https://scheduler.example.com); the endpoints are illustrative, not a specific product's API.
* Posts are only ever *scheduled* for a future time, never published "now".
* The API key is read from an environment variable and never printed.

    python queue_example.py                      # dry run on sample_posts.json, offline
    python queue_example.py --posts my_posts.json
    python queue_example.py --base-url https://scheduler.example.com/api --apply
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol, Sequence

import post_gate as G

HERE = Path(__file__).parent
DEFAULT_KEY_ENV = "SCHEDULER_API_KEY"


class Scheduler(Protocol):
    """What the gate and the queue need from a scheduling service."""
    def product(self, product_id: str) -> dict[str, Any] | None: ...
    def url_status(self, url: str) -> int | None: ...
    def existing_posts(self) -> list[G.Post]: ...
    def approval(self, week_start: str) -> bool: ...
    def create_post(self, post: G.Post) -> str: ...


class DemoScheduler:
    """In-memory stand-in so the example runs offline. Every week is approved."""

    def __init__(self) -> None:
        self.products = {"prod-1001": {"status": "live", "ai": True},
                         "prod-2002": {"status": "live", "ai": False},
                         "prod-3003": {"status": "live", "ai": True}}
        self.created: list[G.Post] = []

    def product(self, product_id: str) -> dict[str, Any] | None:
        return self.products.get(product_id)

    def url_status(self, url: str) -> int | None:
        return 200

    def existing_posts(self) -> list[G.Post]:
        return []

    def approval(self, week_start: str) -> bool:
        return True

    def create_post(self, post: G.Post) -> str:
        self.created.append(post)
        return f"demo-{len(self.created)}"


class HttpScheduler:
    """Illustrative client for a JSON scheduler API. Endpoints below are placeholders."""

    def __init__(self, base_url: str, api_key: str, timeout: float = 15.0) -> None:
        self.base, self.key, self.timeout = base_url.rstrip("/"), api_key, timeout

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        req = urllib.request.Request(
            f"{self.base}{path}", method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.load(resp)

    def product(self, product_id: str) -> dict[str, Any] | None:
        try:
            return self._request("GET", f"/products/{product_id}")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise

    def url_status(self, url: str) -> int | None:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=self.timeout) as r:
                return r.status
        except urllib.error.HTTPError as exc:
            return exc.code
        except (urllib.error.URLError, TimeoutError):
            return None

    def existing_posts(self) -> list[G.Post]:
        rows = self._request("GET", "/posts?status=scheduled")
        return [{"platform": r["platform"], "when": datetime.fromisoformat(r["scheduled_at"]),
                 "blob": json.dumps(r).lower()} for r in rows]

    def approval(self, week_start: str) -> bool:
        return bool(self._request("GET", f"/approvals/{week_start}").get("approved"))

    def create_post(self, post: G.Post) -> str:
        payload = {"platform": post["platform"], "scheduled_at": post["when"].isoformat(),
                   "content": post.get("content"), "title": post.get("title"), "link": post.get("link"),
                   "alt": post.get("alt"),
                   "media": post.get("video") or post.get("gif") or post.get("image") or post.get("media")}
        return str(self._request("POST", "/posts", payload)["id"])


# --------------------------------------------------------------------------- loading
def load_posts(path: Path, now: datetime) -> list[G.Post]:
    """Read posts from JSON. ``when`` is an ISO time; ``when_in_hours`` is relative to ``now``."""
    posts = []
    for raw in json.loads(path.read_text(encoding="utf-8")):
        post = {k: v for k, v in raw.items() if not k.startswith("_")}
        if "when_in_hours" in post:
            post["when"] = now + timedelta(hours=post.pop("when_in_hours"))
        else:
            post["when"] = datetime.fromisoformat(post["when"]).astimezone(timezone.utc)
        posts.append(post)
    return posts


def local_image_info(post: G.Post, base_dir: Path) -> G.Info:
    """Probe the image file if it exists; fall back to inline demo metadata ('image_meta')."""
    name = post.get("video") or post.get("gif") or post.get("image")
    if name and (base_dir / name).is_file():
        return G.image_info_from_bytes((base_dir / name).read_bytes())
    if post.get("image_meta"):
        return {**post["image_meta"], "err": None}
    return {"err": f"image file missing: {name or post.get('media')}"}


def build_ctx(scheduler: Scheduler, now: datetime, base_dir: Path = HERE) -> G.Ctx:
    return G.Ctx(now=now,
                 image_info=lambda p: local_image_info(p, base_dir),
                 product=scheduler.product,
                 url_status=scheduler.url_status,
                 existing=scheduler.existing_posts(),
                 approval=scheduler.approval)


# --------------------------------------------------------------------------- queue
def run_queue(posts: Sequence[G.Post], scheduler: Scheduler, ctx: G.Ctx,
              apply: bool) -> tuple[list[G.Post], list[G.Post]]:
    """Gate every post, print a report, schedule the passing ones only when ``apply`` is True."""
    results = G.run_gate(posts, ctx)
    queued: list[G.Post] = []
    refused: list[G.Post] = []
    for post in sorted(posts, key=lambda p: p["when"]):
        checks = results[id(post)]
        bad = G.failures(checks)
        label = f"{post['platform']:<9} {post['when']:%Y-%m-%d %H:%M} UTC  {G.product_id_of(post) or '-'}"
        if bad:
            refused.append(post)
            print(f"REFUSED      {label}")
            for c in bad:
                print(f"               x {c.name}: {c.msg}")
            continue
        queued.append(post)
        print(f"{'QUEUED' if apply else 'WOULD QUEUE':<12} {label}")
        for c in checks:
            if c.status == G.WARN:
                print(f"               ! {c.name}: {c.msg}")
    if apply:
        for post in queued:
            print(f"  scheduled as {scheduler.create_post(post)}")
    return queued, refused


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Gate and schedule social posts (dry run unless --apply).")
    ap.add_argument("--posts", type=Path, default=HERE / "sample_posts.json")
    ap.add_argument("--base-url", help="scheduler API base URL, e.g. https://scheduler.example.com/api")
    ap.add_argument("--key-env", default=DEFAULT_KEY_ENV, help="environment variable holding the API key")
    ap.add_argument("--apply", action="store_true", help="really schedule the passing posts")
    args = ap.parse_args(argv)

    scheduler: Scheduler
    if args.base_url:
        key = os.environ.get(args.key_env)
        if not key:
            print(f"error: set ${args.key_env} to use --base-url", file=sys.stderr)
            return 2
        scheduler = HttpScheduler(args.base_url, key)
    elif args.apply:
        print("error: --apply needs --base-url (the offline demo never sends anything)", file=sys.stderr)
        return 2
    else:
        scheduler = DemoScheduler()

    now = datetime.now(timezone.utc)
    try:
        posts = load_posts(args.posts, now)
        ctx = build_ctx(scheduler, now, args.posts.parent)
    except (OSError, ValueError, KeyError, urllib.error.URLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print("MODE: " + ("APPLY" if args.apply else "DRY RUN (nothing is sent)"))
    queued, refused = run_queue(posts, scheduler, ctx, args.apply)
    print(f"{len(queued)} passed, {len(refused)} refused"
          + ("" if args.apply else "; re-run with --apply to schedule"))
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
