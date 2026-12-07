"""Quality gate for social posts, run before anything is queued in a scheduler.

The checks are pure functions. Everything that touches the outside world (image
probing, product lookup, link checks, the scheduler's existing queue, approval
records) comes in through a ``Ctx`` object, so the whole gate runs offline in tests.

A post is a plain dict (use None for "not available"):

    platform    'instagram' | 'facebook' | 'pinterest'
    when        timezone-aware datetime (UTC)
    content     caption / pin description
    title       pin title (Pinterest) or a heading (not length-checked elsewhere)
    image       local image file name          media  image URL (Pinterest)
    video       video file name (Reels, video pins)   gif  fallback GIF file name
    link        destination URL                product_id  product identifier
    alt         alt text: None = the source has no alt field, '' = the field is empty

Each check returns ``Check(name, status, msg)`` with status pass | fail | warn | skip.
A post is refused when any check fails. Warnings never block.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, NamedTuple, Sequence

Post = dict[str, Any]
Info = dict[str, Any]


class Check(NamedTuple):
    name: str
    status: str
    msg: str


PASS, FAIL, WARN, SKIP = "pass", "fail", "warn", "skip"

# --------------------------------------------------------------------------- policy
ALLOWED_PLATFORMS = ("instagram", "facebook", "pinterest")
APPROVAL_REQUIRED = {"instagram", "facebook"}      # these need a weekly approval record
STANDING_APPROVAL = {"pinterest"}                  # approved once, for all weeks
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_VIDEO_BYTES = 100 * 1024 * 1024
MIN_LEAD = timedelta(minutes=30)
DUP_WINDOW = timedelta(days=7)
PER_DAY = {"pinterest": 5, "facebook": 1, "instagram": 1}

#: width / height -> (hard_min, hard_max, preferred or None, min_width)
ASPECT: dict[str, tuple[float, float, float | None, int]] = {
    "instagram": (0.8, 1.91, 0.8, 1080),      # 4:5 .. 1.91:1, prefer 1080x1350
    "facebook": (0.0, 1.91, None, 0),         # anything up to 1.91:1
    "pinterest": (0.5, 1.91, 2 / 3, 1000),    # 1:2 .. 1.91:1, prefer 2:3
}
VIDEO = {  # kind -> duration range in seconds, width / height ratio
    "pin": dict(min_s=5, max_s=15, ratio=2 / 3, label="2:3"),
    "reel": dict(min_s=3, max_s=90, ratio=9 / 16, label="9:16"),
}
GIF_RATIO, GIF_MIN_WIDTH = 2 / 3, 500
BLANK_STD = 4.0          # grey-level spread of the first frame below this means "blank"

PRICE_RES = [r"[$€£]\s?\d", r"\d\s?(?:USD|dollars?)\b", r"%\s?off\b", r"\bprices?\b"]
BANNED: list[tuple[str, str, int]] = [   # (label, regex, flags)
    ("cure", r"\bcur(?:e|es|ed|ing)\b", re.I),
    ("treat", r"\btreat(?:s|ed|ing|ment|ments)?\b", re.I),
    ("diagnose", r"\bdiagnos(?:e|es|ed|ing|is)\b", re.I),
    ("clinically proven", r"clinically proven", re.I),
    ("professional-designed claim", r"(?:therapist|doctor|clinician)[- ]designed", re.I),
    ("trademark", r"\b(?:disney|pokemon|marvel|bluey|lego|minecraft)\b", re.I),
]
AI_LINE_RE = re.compile(r"\bAI\b|image generator|artificial intelligence", re.I)
PRODUCT_ID_RE = re.compile(r"/products/([\w-]+)")


# --------------------------------------------------------------------------- context
def _no_video(post: Post) -> Info:
    return {"err": "video probing not available"}


def _utc_day(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


@dataclass
class Ctx:
    """The outside world, injected. Fail-closed defaults: no approval, no video probing.

    now          timezone-aware UTC datetime
    image_info   post -> {w, h, bytes, err}   (err set when unreadable)
    product      product_id -> {status, ai} or None when unknown ('ai': listing discloses AI art)
    url_status   url -> HTTP status int, or None when unreachable
    channel_id   platform -> connected channel id or None
    existing     already queued posts: dicts with platform, when, blob (searchable text)
    local_day    datetime -> 'YYYY-MM-DD' in the shop's time zone (default: UTC date)
    video_info   post -> {codec, container, pix_fmt, w, h, duration, bytes, first_frame_std, err}
    approval     'YYYY-MM-DD' (Monday of the post's week) -> True when a weekly approval exists
    """
    now: datetime
    image_info: Callable[[Post], Info]
    product: Callable[[str], Info | None]
    url_status: Callable[[str], int | None]
    channel_id: Callable[[str], str | None] = lambda platform: platform
    existing: Sequence[Post] = field(default_factory=list)
    local_day: Callable[[datetime], str] = _utc_day
    video_info: Callable[[Post], Info] = _no_video
    approval: Callable[[str], bool] = lambda week_start: False


# --------------------------------------------------------------------------- image
def check_image(post: Post, ctx: Ctx) -> list[Check]:
    info = ctx.image_info(post)
    if info.get("err"):
        return [Check("image", FAIL, info["err"])]
    out: list[Check] = []
    w, h, size = info["w"], info["h"], info["bytes"]
    if size > MAX_IMAGE_BYTES:
        out.append(Check("image-size", FAIL, f"{size / 1048576:.1f} MB > 8 MB"))
    else:
        out.append(Check("image-size", PASS, f"{size / 1024:.0f} KB"))
    lo, hi, pref, minw = ASPECT[post["platform"]]
    r = w / h
    msg = f"{w}x{h} ratio {r:.2f}"
    if not lo <= r <= hi + 0.005:
        out.append(Check("image-aspect", FAIL, f"{msg} outside {lo:.2f}..{hi:.2f}"))
    elif w < minw:
        out.append(Check("image-aspect", FAIL, f"{msg}: width {w} < {minw}"))
    elif pref and abs(r - pref) > 0.03:
        out.append(Check("image-aspect", WARN, f"{msg}, preferred {pref:.2f}"))
    else:
        out.append(Check("image-aspect", PASS, msg))
    return out


# --------------------------------------------------------------------------- video / GIF
def video_kind(post: Post) -> str:
    """Pinterest video pins and Reels (Instagram, Facebook) follow separate rules."""
    return "pin" if post["platform"] == "pinterest" else "reel"


def check_video(post: Post, ctx: Ctx) -> list[Check]:
    info = ctx.video_info(post)
    if info.get("err"):
        return [Check("video", FAIL, info["err"])]
    kind = video_kind(post)
    rule, out = VIDEO[kind], []
    ok_codec = info.get("codec") == "h264" and "mp4" in (info.get("container") or "")
    out.append(Check("video-codec", PASS if ok_codec else FAIL,
                     f"{info.get('codec')} in {info.get('container')}" + ("" if ok_codec else ", need H.264 MP4")))
    if ok_codec and info.get("pix_fmt") not in (None, "yuv420p"):
        out.append(Check("video-pixfmt", WARN, f"pixel format {info['pix_fmt']}, yuv420p is safest"))
    d = info["duration"]
    out.append(Check("video-duration", PASS if rule["min_s"] <= d <= rule["max_s"] else FAIL,
                     f"{d:.1f}s, need {rule['min_s']}-{rule['max_s']}s for a {'pin' if kind == 'pin' else 'Reel'}"))
    r = info["w"] / info["h"]
    out.append(Check("video-aspect", PASS if abs(r - rule["ratio"]) <= 0.02 else FAIL,
                     f"{info['w']}x{info['h']} ratio {r:.3f}, need {rule['label']}"))
    out.append(Check("video-size", PASS if info["bytes"] <= MAX_VIDEO_BYTES else FAIL,
                     f"{info['bytes'] / 1048576:.1f} MB (max 100)"))
    std = info.get("first_frame_std")
    if std is None:
        out.append(Check("video-first-frame", WARN, "first frame not checked"))
    else:
        out.append(Check("video-first-frame", PASS if std >= BLANK_STD else FAIL,
                         f"grey spread {std:.1f}" + ("" if std >= BLANK_STD else ", first frame looks blank")))
    return out


def check_gif(post: Post, ctx: Ctx) -> list[Check]:
    """Fallback for platforms without video API access. Own rules: 540 px wide is fine."""
    info = ctx.image_info(post)
    if info.get("err"):
        return [Check("gif", FAIL, info["err"])]
    out = [Check("gif-size", PASS if info["bytes"] <= MAX_IMAGE_BYTES else FAIL,
                 f"{info['bytes'] / 1048576:.1f} MB (max 8)")]
    r = info["w"] / info["h"]
    ok = abs(r - GIF_RATIO) <= 0.03 and info["w"] >= GIF_MIN_WIDTH
    out.append(Check("gif-aspect", PASS if ok else FAIL,
                     f"{info['w']}x{info['h']} ratio {r:.2f}, need 2:3 and width >= {GIF_MIN_WIDTH}"))
    return out


# --------------------------------------------------------------------------- product
def product_id_of(post: Post) -> str | None:
    if post.get("product_id"):
        return str(post["product_id"])
    m = PRODUCT_ID_RE.search(post.get("link") or "") or PRODUCT_ID_RE.search(post.get("content") or "")
    return m.group(1) if m else None


def check_product(post: Post, ctx: Ctx) -> list[Check]:
    pid = product_id_of(post)
    if not pid:
        return [Check("product", FAIL, "no product id found")]
    info = ctx.product(pid)
    out: list[Check] = []
    if info is None:
        out.append(Check("product", FAIL, f"{pid}: not found / cannot be read"))
    elif str(info.get("status", "")).lower() != "live":
        out.append(Check("product", FAIL, f"{pid} is {info.get('status')}, not live"))
    else:
        out.append(Check("product", PASS, f"{pid} live"))
    link = post.get("link") or f"https://shop.example.com/products/{pid}"
    st = ctx.url_status(link)
    if st == 200:
        out.append(Check("link", PASS, "200"))
    elif st is None:
        out.append(Check("link", WARN, "could not be reached from here"))
    elif st == 403:
        out.append(Check("link", WARN, "storefront answers bots with 403; product status was verified through the API"))
    else:
        out.append(Check("link", FAIL, f"HTTP {st}"))
    return out


# --------------------------------------------------------------------------- caption
def check_caption(post: Post, ctx: Ctx) -> list[Check]:
    plat = post["platform"]
    content = post.get("content") or ""
    text = content + "\n" + ((post.get("title") or "") if plat == "pinterest" else "")
    out: list[Check] = []
    hits = [p for p in PRICE_RES if re.search(p, text, re.I)]
    out.append(Check("no-price", FAIL, "price/discount wording found") if hits else Check("no-price", PASS, ""))
    bad = [label for label, rx, flags in BANNED if re.search(rx, text, flags)]
    out.append(Check("banned-words", FAIL, "found: " + ", ".join(bad)) if bad else Check("banned-words", PASS, ""))
    if plat == "instagram":
        tags = re.findall(r"(?<!\w)#\w+", content)
        if len(content) > 2200:
            out.append(Check("length", FAIL, f"{len(content)} chars > 2200"))
        elif len(tags) > 30:
            out.append(Check("length", FAIL, f"{len(tags)} hashtags > 30"))
        else:
            out.append(Check("length", PASS, f"{len(content)} chars, {len(tags)} hashtags"))
    elif plat == "pinterest":
        t = post.get("title") or ""
        status = FAIL if len(t) > 100 or len(content) > 500 else PASS
        out.append(Check("length", status, f"title {len(t)}/100, description {len(content)}/500"))
    else:
        out.append(Check("length", PASS, f"{len(content)} chars"))
    alt = post.get("alt")
    if alt is None:
        out.append(Check("alt-text", SKIP, "source has no alt text"))
    elif not alt.strip():
        out.append(Check("alt-text", FAIL, "alt text field is empty"))
    elif len(alt) > 1000:
        out.append(Check("alt-text", FAIL, f"{len(alt)} chars > 1000"))
    else:
        out.append(Check("alt-text", PASS, f"{len(alt)} chars"))
    return out


# --------------------------------------------------------------------------- AI disclosure
def check_ai(post: Post, ctx: Ctx) -> list[Check]:
    """If the product page discloses AI art, the caption must carry an AI line too."""
    pid = product_id_of(post)
    info = ctx.product(pid) if pid else None
    if info is None or info.get("ai") is None:
        return [Check("ai-disclosure", WARN, "product text not readable, not checked")]
    caption_ai = bool(AI_LINE_RE.search((post.get("content") or "") + " " + (post.get("title") or "")))
    if info["ai"] and not caption_ai:
        return [Check("ai-disclosure", FAIL, "product discloses AI art, caption has no AI line")]
    if caption_ai and not info["ai"]:
        return [Check("ai-disclosure", WARN, "caption mentions AI but the product page does not")]
    return [Check("ai-disclosure", PASS, "AI line present" if info["ai"] else "no AI art")]


# --------------------------------------------------------------------------- channel + approval
def check_channel(post: Post, ctx: Ctx) -> list[Check]:
    plat = post["platform"]
    if plat not in ALLOWED_PLATFORMS:
        return [Check("channel", FAIL, f"platform '{plat}' is not allowed (allowed: {', '.join(ALLOWED_PLATFORMS)})")]
    if not ctx.channel_id(plat):
        return [Check("channel", FAIL, f"no connected {plat} channel")]
    return [Check("channel", PASS, plat)]


def week_start(day: str) -> str:
    """Monday of the ISO week containing 'YYYY-MM-DD'."""
    d = datetime.strptime(day, "%Y-%m-%d")
    return (d - timedelta(days=d.weekday())).strftime("%Y-%m-%d")


def check_approval(post: Post, ctx: Ctx) -> list[Check]:
    plat = post["platform"]
    if plat in STANDING_APPROVAL:
        return [Check("approval", SKIP, "standing approval")]
    if plat not in APPROVAL_REQUIRED:
        return [Check("approval", PASS, "")]
    week = week_start(ctx.local_day(post["when"]))
    if ctx.approval(week):
        return [Check("approval", PASS, f"week of {week}")]
    return [Check("approval", FAIL, f"no approval record for the week of {week}")]


# --------------------------------------------------------------------------- schedule + duplicates
def _media_key(post: Post) -> str:
    p = post.get("video") or post.get("gif") or post.get("image") or (post.get("media") or "").split("?")[0]
    return (p or "").replace("\\", "/").rsplit("/", 1)[-1].lower()


def _mentions(blob: str, token: str) -> bool:
    return bool(re.search(rf"(?<![\w-]){re.escape(token)}(?![\w-])", blob))


def check_schedule(post: Post, ctx: Ctx, earlier: Sequence[Post]) -> list[Check]:
    when, plat = post["when"], post["platform"]
    out: list[Check] = []
    if when < ctx.now + MIN_LEAD:
        out.append(Check("schedule-future", FAIL, f"{when:%Y-%m-%d %H:%M} UTC is less than 30 min ahead"))
    else:
        out.append(Check("schedule-future", PASS, ""))
    day = ctx.local_day(when)
    n = sum(1 for e in [*ctx.existing, *earlier] if e["platform"] == plat and ctx.local_day(e["when"]) == day)
    if n + 1 > PER_DAY[plat]:
        out.append(Check("per-day", FAIL, f"{n + 1} {plat} posts on {day} (max {PER_DAY[plat]})"))
    else:
        out.append(Check("per-day", PASS, f"{n + 1}/{PER_DAY[plat]} on {day}"))
    return out


def check_duplicates(post: Post, ctx: Ctx, earlier: Sequence[Post]) -> list[Check]:
    """Same media, or (Instagram/Facebook) same product, on the same channel within 7 days.

    Pinterest: several pins per product are by design, so only the media counts there.
    """
    plat, key, pid = post["platform"], _media_key(post), product_id_of(post)
    pool = [e for e in ctx.existing if e["platform"] == plat]
    pool += [dict(e, blob=json.dumps({"media": _media_key(e), "product": product_id_of(e)}).lower())
             for e in earlier if e["platform"] == plat]
    for e in pool:
        if abs(e["when"] - post["when"]) >= DUP_WINDOW:
            continue
        blob = e["blob"].lower()
        if key and key in blob:
            return [Check("no-duplicate", FAIL, f"media {key} already queued on {plat} within 7 days")]
        if plat != "pinterest" and pid and _mentions(blob, pid.lower()):
            return [Check("no-duplicate", FAIL, f"product {pid} already posted on {plat} within 7 days")]
    return [Check("no-duplicate", PASS, "")]


# --------------------------------------------------------------------------- run
def run_gate(posts: Sequence[Post], ctx: Ctx) -> dict[int, list[Check]]:
    """Check every post, in time order. Returns {id(post): [Check, ...]}.

    Only posts that would really be queued count towards the per-day and duplicate rules
    of the posts after them.
    """
    results: dict[int, list[Check]] = {}
    earlier: list[Post] = []
    for p in sorted(posts, key=lambda x: x["when"]):
        checks = check_channel(p, ctx)
        if checks[0].status == PASS:
            media = check_video if p.get("video") else (check_gif if p.get("gif") else check_image)
            for fn in (media, check_product, check_caption, check_ai, check_approval):
                checks += fn(p, ctx)
            checks += check_schedule(p, ctx, earlier)
            checks += check_duplicates(p, ctx, earlier)
        results[id(p)] = checks
        if not failures(checks):
            earlier.append(p)
    return results


def failures(checks: Sequence[Check]) -> list[Check]:
    return [c for c in checks if c.status == FAIL]


# --------------------------------------------------------------------------- image probing (stdlib)
def image_size(data: bytes) -> tuple[int, int] | None:
    """Width and height of a PNG, GIF or JPEG from its header bytes, or None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 <= len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker == 0xFF:
                i += 1
            elif marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
            elif 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
            else:
                i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    return None


def image_info_from_bytes(data: bytes) -> Info:
    """The dict shape ``Ctx.image_info`` returns, read from raw file bytes."""
    size = image_size(data)
    if size is None:
        return {"err": "not a readable PNG, GIF or JPEG image"}
    return {"w": size[0], "h": size[1], "bytes": len(data), "err": None}
