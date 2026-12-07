#!/usr/bin/env python3
"""Lint a product-listing spec before anything is pushed to a marketplace.

A spec is a small JSON file:

    {"title": "...", "tags": ["...", ...], "description": "...", "price": 4.99,
     "image_count": 10, "file_count": 3}

``lint(spec)`` returns a list of ``Issue`` objects with level ``error`` or ``warning``.
The command line exits 1 when there is at least one error (or any issue with ``--strict``),
2 when the spec cannot be read, and 0 otherwise.

    python lint_listing.py sample_spec.json
    python lint_listing.py sample_spec.json --json --strict

Rules are plain data in ``DEFAULT_RULES``; pass ``--rules file.json`` to override parts of it.
Pure standard library.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

ERROR, WARNING = "error", "warning"

DEFAULT_RULES: dict[str, Any] = {
    "title": {"max_words": 14, "max_chars": 140},
    "tags": {"count": 13, "max_chars": 20},
    "description": {"min_words": 250},
    "images": {"min": 10},
    "files": {"max": 5},
    # A made-up price ladder. Real shops keep theirs in config for the same reason.
    "price_ladder": [2.99, 3.99, 5.49, 7.99, 11.99],
    # Words that are never allowed anywhere in the listing text (regex alternatives).
    "medical_claims": [r"cur(?:e|es|ed|ing)", r"treat(?:s|ed|ing|ment|ments)?",
                       r"diagnos(?:e|es|ed|ing|is)", r"clinically proven", r"therapeutic",
                       r"(?:therapist|doctor|clinician)[- ]designed"],
    # Protected brands and characters. Extend this list for your own niche.
    "trademarks": ["disney", "pokemon", "marvel", "bluey", "paw patrol", "hello kitty",
                   "lego", "minecraft", "peppa pig", "mickey mouse", "barbie", "nintendo"],
    "title_filler": ["digital download", "printable pdf", "instant download", "pdf download"],
    "subjective_words": ["best", "perfect", "amazing", "beautiful", "stunning", "cute", "awesome"],
    "filler_tags": ["digital download", "printable", "instant download"],
    "ai_disclosure": r"\bAI\b|\bAI-generated\b|image generator|artificial intelligence",
}

STOPWORDS = {"a", "an", "and", "the", "for", "of", "to", "with", "in", "on", "or", "&", "|"}
PRICE_TEXT = re.compile(r"[$€£]\s?\d|\d\s?(?:usd|dollars?)\b|%\s?off\b|\bsale\b|\bfree shipping\b", re.I)


@dataclass(frozen=True)
class Issue:
    level: str      # "error" | "warning"
    field: str      # which part of the spec
    message: str


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in override.items():
        out[key] = _merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    rules = copy.deepcopy(DEFAULT_RULES)
    return _merge(rules, json.loads(Path(path).read_text(encoding="utf-8"))) if path else rules


def _words(text: str) -> list[str]:
    return re.findall(r"[\w'’&-]+", text)


def _find_phrases(text: str, phrases: Sequence[str]) -> list[str]:
    return [p for p in phrases if re.search(rf"(?<!\w){re.escape(p)}(?!\w)", text, re.I)]


# --------------------------------------------------------------------------- checks
def check_title(spec: dict[str, Any], rules: dict[str, Any]) -> list[Issue]:
    title = spec.get("title")
    if not isinstance(title, str) or not title.strip():
        return [Issue(ERROR, "title", "title is missing")]
    out: list[Issue] = []
    cfg = rules["title"]
    words = _words(title)
    if len(words) > cfg["max_words"]:
        out.append(Issue(ERROR, "title", f"{len(words)} words, maximum is {cfg['max_words']}"))
    if len(title) > cfg["max_chars"]:
        out.append(Issue(ERROR, "title", f"{len(title)} characters, maximum is {cfg['max_chars']}"))
    seen: dict[str, int] = {}
    for w in words:
        key = w.lower().strip("'’-")
        if key and key not in STOPWORDS:
            seen[key] = seen.get(key, 0) + 1
    repeated = sorted(w for w, n in seen.items() if n > 1)
    if repeated:
        out.append(Issue(ERROR, "title", "repeated words: " + ", ".join(repeated)))
    filler = _find_phrases(title, rules["title_filler"])
    if filler:
        out.append(Issue(ERROR, "title", "filler phrases the marketplace already implies: " + ", ".join(filler)))
    if PRICE_TEXT.search(title):
        out.append(Issue(ERROR, "title", "price or sale wording in the title"))
    subjective = _find_phrases(title, rules["subjective_words"])
    if subjective:
        out.append(Issue(WARNING, "title", "subjective words: " + ", ".join(subjective)))
    if not re.search(r"[|:,]", title):
        out.append(Issue(WARNING, "title", "no separators; split into 2-4 phrases with | : or ,"))
    return out


def check_tags(spec: dict[str, Any], rules: dict[str, Any]) -> list[Issue]:
    tags = spec.get("tags")
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        return [Issue(ERROR, "tags", "tags must be a list of strings")]
    cfg, out = rules["tags"], []
    if len(tags) > cfg["count"]:
        out.append(Issue(ERROR, "tags", f"{len(tags)} tags, maximum is {cfg['count']}"))
    elif len(tags) < cfg["count"]:
        out.append(Issue(WARNING, "tags", f"{len(tags)} tags, {cfg['count'] - len(tags)} slots unused"))
    seen: set[str] = set()
    for raw in tags:
        tag = " ".join(raw.split())
        norm = tag.lower()
        if not tag:
            out.append(Issue(ERROR, "tags", "empty tag"))
            continue
        if len(tag) > cfg["max_chars"]:
            out.append(Issue(ERROR, "tags", f"'{tag}' is {len(tag)} characters, maximum is {cfg['max_chars']}"))
        if norm in seen:
            out.append(Issue(ERROR, "tags", f"duplicate tag '{tag}'"))
        seen.add(norm)
        if norm in rules["filler_tags"]:
            out.append(Issue(WARNING, "tags", f"'{tag}' is filler; the marketplace already knows the format"))
        elif len(tag.split()) < 2:
            out.append(Issue(WARNING, "tags", f"'{tag}' is a single word; multi-word tags match more searches"))
    return out


def check_banned(spec: dict[str, Any], rules: dict[str, Any]) -> list[Issue]:
    """Medical claims and protected brand names, anywhere in the listing text."""
    parts = {"title": spec.get("title") or "", "description": spec.get("description") or "",
             "tags": " | ".join(t for t in spec.get("tags") or [] if isinstance(t, str))}
    medical = re.compile(r"\b(?:" + "|".join(rules["medical_claims"]) + r")\b", re.I)
    out: list[Issue] = []
    for field, text in parts.items():
        hits = sorted({m.group(0).lower() for m in medical.finditer(text)})
        if hits:
            out.append(Issue(ERROR, field, "medical or outcome claim: " + ", ".join(hits)))
        marks = _find_phrases(text, rules["trademarks"])
        if marks:
            out.append(Issue(ERROR, field, "protected brand or character name: " + ", ".join(marks)))
    return out


def check_description(spec: dict[str, Any], rules: dict[str, Any]) -> list[Issue]:
    text = spec.get("description")
    if not isinstance(text, str) or not text.strip():
        return [Issue(ERROR, "description", "description is missing")]
    out: list[Issue] = []
    if not re.search(rules["ai_disclosure"], text):
        out.append(Issue(ERROR, "description", "no AI-disclosure line (say how AI was used to make the artwork)"))
    n = len(text.split())
    if n < rules["description"]["min_words"]:
        out.append(Issue(WARNING, "description", f"{n} words, aim for at least {rules['description']['min_words']}"))
    return out


def check_price(spec: dict[str, Any], rules: dict[str, Any]) -> list[Issue]:
    try:
        price = float(spec["price"])
    except (KeyError, TypeError, ValueError):
        return [Issue(ERROR, "price", "price is missing or not a number")]
    if not any(abs(price - step) < 0.005 for step in rules["price_ladder"]):
        ladder = ", ".join(f"{p:.2f}" for p in rules["price_ladder"])
        return [Issue(ERROR, "price", f"{price:.2f} is not on the price ladder ({ladder})")]
    return []


def check_assets(spec: dict[str, Any], rules: dict[str, Any]) -> list[Issue]:
    out: list[Issue] = []
    for key, limit, field, label, is_min in (
            ("image_count", rules["images"]["min"], "images", "images", True),
            ("file_count", rules["files"]["max"], "files", "digital files", False)):
        value = spec.get(key)
        if not isinstance(value, int) or isinstance(value, bool):
            out.append(Issue(WARNING, field, f"{key} not provided, not checked"))
        elif is_min and value < limit:
            out.append(Issue(ERROR, field, f"{value} {label}, minimum is {limit}"))
        elif not is_min and value > limit:
            out.append(Issue(ERROR, field, f"{value} {label}, maximum is {limit}"))
    return out


def lint(spec: dict[str, Any], rules: dict[str, Any] | None = None) -> list[Issue]:
    """Run every check. Errors first, then warnings, each group in field order."""
    rules = rules or DEFAULT_RULES
    issues: list[Issue] = []
    for check in (check_title, check_tags, check_banned, check_description, check_price, check_assets):
        issues += check(spec, rules)
    return sorted(issues, key=lambda i: i.level != ERROR)


def exit_code(issues: Sequence[Issue], strict: bool = False) -> int:
    return 1 if any(i.level == ERROR or strict for i in issues) else 0


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Lint a product-listing spec (JSON).")
    ap.add_argument("spec", help="path to the spec JSON")
    ap.add_argument("--rules", help="JSON file overriding parts of the default rules")
    ap.add_argument("--strict", action="store_true", help="treat warnings as failures too")
    ap.add_argument("--json", action="store_true", help="print issues as JSON")
    args = ap.parse_args(argv)
    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        if not isinstance(spec, dict):
            raise ValueError("spec must be a JSON object")
        issues = lint(spec, load_rules(args.rules))
    except (OSError, ValueError) as exc:     # JSONDecodeError is a ValueError
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps([asdict(i) for i in issues], indent=2))
    else:
        for i in issues:
            print(f"{i.level.upper():<7} {i.field:<12} {i.message}")
        errors = sum(i.level == ERROR for i in issues)
        print(f"{'FAIL' if exit_code(issues, args.strict) else 'PASS'}: "
              f"{errors} error(s), {len(issues) - errors} warning(s)")
    return exit_code(issues, args.strict)


if __name__ == "__main__":
    sys.exit(main())
