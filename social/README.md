# social

A quality gate that every social post must pass before it is queued, plus a dry-run-first queue
example. Pure standard library, Python 3.11+, fully testable offline.

The principle: **an automated pipeline should be able to say no.** Posts are cheap to write and
expensive to get wrong (a price in a caption, a duplicate, a broken link, a medical claim, a missing
AI disclosure). The gate turns each of those into a named, testable check.

## post_gate.py

`run_gate(posts, ctx)` returns a list of `Check(name, status, msg)` per post, with status
`pass`, `fail`, `warn` or `skip`. Any `fail` refuses the post; warnings never block.

| Group | Checks |
|---|---|
| Channel | platform is on the allow-list and a channel is connected |
| Approval | a weekly approval record exists for the post's week (Instagram, Facebook); Pinterest runs on a standing approval |
| Image | file readable, at most 8 MB, aspect ratio and minimum width per platform, preferred ratio warns |
| Video and GIF | H.264 MP4, duration and aspect per Reel or video pin, 100 MB cap, blank first frame; GIF fallback has its own rules |
| Product | the product exists and is `live`; the link answers (a 403 from a bot-blocking storefront is only a warning) |
| Caption | no prices or discounts, no banned words (medical claims, trademarks), platform length limits, alt text not empty |
| AI disclosure | if the product page discloses AI art, the caption must carry an AI line |
| Schedule | at least 30 minutes ahead, per-day cap per platform |
| Duplicates | same media, or the same product on Instagram/Facebook, on the same channel within 7 days |

Posts are processed in time order, and only posts that would really be queued count toward the
per-day and duplicate rules of later posts.

### Everything external is injected

`Ctx` is a small dataclass of callables, so the gate itself never touches the network or a database:

```python
ctx = Ctx(now=utc_now,
          image_info=lambda post: {"w": 1080, "h": 1350, "bytes": 310_000, "err": None},
          product=lambda pid: {"status": "live", "ai": False},   # None when unknown
          url_status=lambda url: 200,
          existing=already_queued_posts,                          # from the scheduler
          approval=lambda week_start: week_start in approved_weeks)
```

Defaults are fail-closed: with no `approval` callable every Instagram or Facebook post is refused,
and with no `video_info` every video is refused. `image_info_from_bytes()` reads PNG, GIF and JPEG
dimensions from raw bytes, so even image probing needs no third-party library.

### Post shape

A post is a plain dict: `platform`, `when` (UTC datetime), `content`, `title`, `image` / `media` /
`video` / `gif`, `link`, `product_id`, `alt`. `alt=None` means the source has no alt-text field
(check skipped); `alt=""` means the field exists but is empty (fail).

## queue_example.py

Shows how the gate sits in front of a scheduler API.

```bash
python social/queue_example.py                 # dry run, offline demo data
python social/queue_example.py --posts my_posts.json
python social/queue_example.py --base-url https://scheduler.example.com/api --apply
```

- **Dry run by default.** Nothing is sent unless `--apply` is passed, and `--apply` also requires
  `--base-url` and an API key in an environment variable (`SCHEDULER_API_KEY` by default). The key is
  never printed.
- **Schedule only.** Posts are created for a future time, never published immediately.
- **Offline demo.** Without `--base-url` a `DemoScheduler` supplies products, approvals and an empty
  queue. `HttpScheduler` is an illustrative client for a JSON API at placeholder URLs; adapt the
  endpoints to your scheduler.

Demo output (one post is refused on purpose because its caption names a price; exit code 1):

```
MODE: DRY RUN (nothing is sent)
WOULD QUEUE  instagram 2026-12-10 15:52 UTC  prod-1001
WOULD QUEUE  pinterest 2026-12-10 16:52 UTC  prod-2002
WOULD QUEUE  facebook  2026-12-10 17:52 UTC  prod-1001
REFUSED      instagram 2026-12-12 15:52 UTC  prod-3003
               x no-price: price/discount wording found
3 passed, 1 refused; re-run with --apply to schedule
```

`sample_posts.json` is invented data. Its `image_meta` field stands in for real image files.

## Tests

```bash
python -m unittest discover -s social -p "test_*.py"
```

`test_post_gate.py` covers every check above, including the fail-closed defaults, the weekly
approval lookup and the stdlib image probe. `test_queue_example.py` checks that a dry run sends
nothing and that `--apply` is refused without an explicit target.

Part of a template for AI-automated digital storefronts.
