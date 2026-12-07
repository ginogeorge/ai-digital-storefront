#!/usr/bin/env python3
"""Idea engine: rank candidate digital-product ideas with a weighted 0-100 score.

Every candidate first goes through a *gate* (hard rules), then, if it is not
rejected, receives a score built from six weighted components:

    demand 30 + competition 25 + conversion 15 + season 10 + line fit 10 + build cost 10

Gate outcomes
    rejected     IP look-alike risk, child-safety risk, duplicate, or no product-line fit.
                 IP and child-safety rejections are never overridable.
    watch        Not rejected, but not ready: demand below the floor, or the season has passed.
    shortlisted  Passed the gate; ranked by score.

All numbers live in a rules dict (``DEFAULT_RULES``, mirrored in ``rules.json``),
so tuning the engine never means editing code. Pure standard library.

    python score.py sample_ideas.csv
    python score.py sample_ideas.csv --rules rules.json --top 5 --json
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

DEFAULT_RULES: dict[str, Any] = {
    "weights": {"demand": 30, "competition": 25, "conversion": 15,
                "season": 10, "line_fit": 10, "build_cost": 10},
    # Demand is log-scaled between a floor (0 points) and a ceiling (full points),
    # separately for marketplace searches (30 days) and web searches (per month).
    "demand": {"search_floor": 150, "search_ceiling": 2000,
               "web_floor": 1000, "web_ceiling": 20000},
    # Competition: ratio = competing listings / searches. Lower is better.
    # Bands are the quartiles of the candidate pool (<=p25, <=median, <=p75, above).
    "competition": {"min_cluster": 4,
                    "band_fractions": [1.0, 0.52, 0.24, 0.0],
                    "fallback_ratio_cuts": [0.5, 1.0, 2.0]},
    "conversion": {"max_band": 4},
    # Season: weeks until the product must be live. Blank = evergreen.
    "season": {"window_weeks": [0, 10], "peak_weeks": [4, 10],
               "fractions": {"peak": 1.0, "evergreen": 0.5, "late": 0.3, "early": 0.5}},
    "line_fit": {"fills_gap": 1.0, "fits_line": 0.5},
    "build_cost": {"free_max_images": 0, "cheap_max_images": 15,
                   "fractions": {"free": 1.0, "cheap": 0.6, "expensive": 0.2}},
    "min_shortlist": 7,
}

SHORTLISTED, WATCH, REJECTED = "shortlisted", "watch", "rejected"
LINE_FIT_VALUES = ("fills_gap", "fits_line", "none")


# --------------------------------------------------------------------------- rules
def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def validate_rules(rules: dict[str, Any]) -> dict[str, Any]:
    """Raise ValueError when the weights do not add up to 100."""
    total = sum(rules["weights"].values())
    if abs(total - 100) > 1e-9:
        raise ValueError(f"weights must sum to 100, got {total}")
    return rules


def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    """Defaults, optionally overridden by a JSON file (partial files are fine)."""
    rules = copy.deepcopy(DEFAULT_RULES)
    if path:
        rules = _merge(rules, json.loads(Path(path).read_text(encoding="utf-8")))
    return validate_rules(rules)


# --------------------------------------------------------------------------- data
@dataclass(frozen=True)
class Idea:
    name: str
    searches_30d: float | None = None       # marketplace searches, last 30 days
    web_searches_mo: float | None = None    # web searches per month (optional second source)
    competing: float | None = None          # competing listings for the lead term
    cvr_band: int | None = None             # conversion evidence, 0 (none) .. 4 (strong)
    weeks_to_live_by: float | None = None   # None = evergreen; negative = deadline passed
    line_fit: str = "fits_line"             # fills_gap | fits_line | none
    ai_images: int = 0                      # generated images the build needs
    ip_risk: bool = False                   # look-alike of a protected character or brand
    child_safety_risk: bool = False
    duplicate: bool = False                 # we already sell this lead term


@dataclass
class Result:
    idea: Idea
    status: str
    score: float
    components: dict[str, float]
    reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"idea": self.idea.name, "status": self.status, "score": self.score,
                "components": self.components, "reasons": self.reasons, "flags": self.flags}


def _num(text: str | None) -> float | None:
    text = (text or "").strip().replace(",", "")
    return float(text) if text else None


def _flag(text: str | None) -> bool:
    return (text or "").strip().lower() in {"1", "y", "yes", "true"}


def parse_ideas(rows: Iterable[dict[str, str]]) -> list[Idea]:
    """Turn CSV rows into Idea objects. Missing optional columns become None/defaults."""
    ideas: list[Idea] = []
    for n, row in enumerate(rows, start=1):
        name = (row.get("idea") or "").strip()
        if not name:
            raise ValueError(f"row {n}: 'idea' is required")
        fit = (row.get("line_fit") or "fits_line").strip().lower()
        if fit not in LINE_FIT_VALUES:
            raise ValueError(f"row {n} ({name}): line_fit must be one of {LINE_FIT_VALUES}, got {fit!r}")
        cvr = _num(row.get("cvr_band"))
        ideas.append(Idea(
            name=name,
            searches_30d=_num(row.get("searches_30d")),
            web_searches_mo=_num(row.get("web_searches_mo")),
            competing=_num(row.get("competing_listings")),
            cvr_band=None if cvr is None else int(cvr),
            weeks_to_live_by=_num(row.get("weeks_to_live_by")),
            line_fit=fit,
            ai_images=int(_num(row.get("ai_images")) or 0),
            ip_risk=_flag(row.get("ip_risk")),
            child_safety_risk=_flag(row.get("child_safety_risk")),
            duplicate=_flag(row.get("duplicate")),
        ))
    return ideas


def read_csv(path: str | Path) -> list[Idea]:
    """Read a candidates CSV. Lines starting with '#' are comments."""
    with open(path, newline="", encoding="utf-8") as fh:
        lines = [ln for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    return parse_ideas(csv.DictReader(lines))


# --------------------------------------------------------------------------- gate
def _in_window(idea: Idea, rules: dict[str, Any]) -> bool:
    lo, hi = rules["season"]["window_weeks"]
    return idea.weeks_to_live_by is not None and lo <= idea.weeks_to_live_by <= hi


def gate(idea: Idea, rules: dict[str, Any]) -> tuple[str, list[str]]:
    """Return (status, reasons). Hard rejects win over watch."""
    rejects: list[str] = []
    if idea.ip_risk:
        rejects.append("IP look-alike risk (never overridable)")
    if idea.child_safety_risk:
        rejects.append("child-safety risk (never overridable)")
    if idea.duplicate:
        rejects.append("duplicate of an existing listing")
    if idea.line_fit == "none":
        rejects.append("does not fit any product line")
    if rejects:
        return REJECTED, rejects

    watch: list[str] = []
    if idea.weeks_to_live_by is not None and idea.weeks_to_live_by < rules["season"]["window_weeks"][0]:
        watch.append("season passed; revisit next year")
    d = rules["demand"]
    has_demand = ((idea.searches_30d or 0) >= d["search_floor"]
                  or (idea.web_searches_mo or 0) >= d["web_floor"]
                  or _in_window(idea, rules))
    if not has_demand:
        watch.append(f"demand below floor (needs {d['search_floor']:g}+ searches/30d, "
                     f"{d['web_floor']:g}+ web searches/mo, or a seasonal slot)")
    return (WATCH, watch) if watch else (SHORTLISTED, [])


# --------------------------------------------------------------------------- score
def _log_fraction(value: float | None, floor: float, ceiling: float) -> float:
    """0 at or below the floor, 1 at or above the ceiling, log-linear in between."""
    if value is None or value < floor or value <= 0:
        return 0.0
    span = math.log10(ceiling) - math.log10(floor)
    return min(1.0, max(0.0, (math.log10(value) - math.log10(floor)) / span))


def competition_ratio(idea: Idea) -> float | None:
    if idea.competing is None or not idea.searches_30d:
        return None
    return idea.competing / idea.searches_30d


def competition_cuts(ideas: Sequence[Idea], rules: dict[str, Any]) -> tuple[float, float, float]:
    """Quartile cut points of the pool's ratios; fixed fallback when the pool is too small."""
    ratios = [r for r in map(competition_ratio, ideas) if r is not None]
    cfg = rules["competition"]
    if len(ratios) < cfg["min_cluster"]:
        return tuple(cfg["fallback_ratio_cuts"])  # type: ignore[return-value]
    q1, q2, q3 = statistics.quantiles(ratios, n=4, method="inclusive")
    return q1, q2, q3


def _competition_fraction(ratio: float, cuts: tuple[float, float, float], rules: dict[str, Any]) -> float:
    bands = rules["competition"]["band_fractions"]
    for cut, fraction in zip(cuts, bands):
        if ratio <= cut:               # ties go to the better band
            return fraction
    return bands[3]


def _season_fraction(idea: Idea, rules: dict[str, Any]) -> float:
    fr = rules["season"]["fractions"]
    weeks = idea.weeks_to_live_by
    if weeks is None:
        return fr["evergreen"]
    lo, hi = rules["season"]["peak_weeks"]
    if lo <= weeks <= hi:
        return fr["peak"]
    if weeks > rules["season"]["window_weeks"][1]:
        return fr["early"]
    return fr["late"]


def _build_fraction(idea: Idea, rules: dict[str, Any]) -> float:
    cfg = rules["build_cost"]
    if idea.ai_images <= cfg["free_max_images"]:
        return cfg["fractions"]["free"]
    if idea.ai_images <= cfg["cheap_max_images"]:
        return cfg["fractions"]["cheap"]
    return cfg["fractions"]["expensive"]


def score_components(idea: Idea, cuts: tuple[float, float, float],
                     rules: dict[str, Any]) -> tuple[dict[str, float], list[str]]:
    """Points per component (already multiplied by the weights) plus data-quality flags."""
    w, d, flags = rules["weights"], rules["demand"], []
    demand = max(_log_fraction(idea.searches_30d, d["search_floor"], d["search_ceiling"]),
                 _log_fraction(idea.web_searches_mo, d["web_floor"], d["web_ceiling"]))
    ratio = competition_ratio(idea)
    if ratio is None:
        competition = 0.0
        flags.append("competition unverified")
    else:
        competition = _competition_fraction(ratio, cuts, rules)
    if idea.cvr_band is None:
        conversion = 0.0
        flags.append("conversion unverified")
    else:
        conversion = min(max(idea.cvr_band, 0), rules["conversion"]["max_band"]) / rules["conversion"]["max_band"]
    fit = {"fills_gap": rules["line_fit"]["fills_gap"], "fits_line": rules["line_fit"]["fits_line"]}.get(idea.line_fit, 0.0)
    fractions = {"demand": demand, "competition": competition, "conversion": conversion,
                 "season": _season_fraction(idea, rules), "line_fit": fit,
                 "build_cost": _build_fraction(idea, rules)}
    return {k: round(w[k] * f, 2) for k, f in fractions.items()}, flags


def score_ideas(ideas: Sequence[Idea], rules: dict[str, Any] | None = None) -> list[Result]:
    """Gate and score every idea. Order of the input is preserved."""
    rules = validate_rules(rules or load_rules())
    cuts = competition_cuts(ideas, rules)
    results = []
    for idea in ideas:
        status, reasons = gate(idea, rules)
        components, flags = score_components(idea, cuts, rules)
        results.append(Result(idea, status, round(sum(components.values()), 1), components, reasons, flags))
    return results


def rank(results: Sequence[Result]) -> list[Result]:
    """Shortlisted ideas first by score (ties by name), then watch, then rejected."""
    order = {SHORTLISTED: 0, WATCH: 1, REJECTED: 2}
    return sorted(results, key=lambda r: (order[r.status], -r.score, r.idea.name))


# --------------------------------------------------------------------------- output
def format_report(results: Sequence[Result], rules: dict[str, Any], top: int | None = None) -> str:
    ranked = rank(results)
    short = [r for r in ranked if r.status == SHORTLISTED]
    shown = short[:top] if top else short
    lines = [f"{len(short)} of {len(results)} ideas pass the gate"]
    need = rules["min_shortlist"]
    if len(short) < need:
        lines.append(f"Shortfall: {need - len(short)} fewer than the target of {need}. "
                     f"Do not lower the gate; add new candidate ideas instead.")
    lines += ["", f"{'#':>2}  {'idea':<28} {'score':>5}  {'dem':>5} {'comp':>5} {'conv':>5} {'seas':>5} {'fit':>5} {'cost':>5}  flags"]
    for i, r in enumerate(shown, start=1):
        c = r.components
        lines.append(f"{i:>2}  {r.idea.name:<28} {r.score:>5.1f}  {c['demand']:>5.1f} {c['competition']:>5.1f} "
                     f"{c['conversion']:>5.1f} {c['season']:>5.1f} {c['line_fit']:>5.1f} {c['build_cost']:>5.1f}  "
                     f"{'; '.join(r.flags)}")
    rest = [r for r in ranked if r.status != SHORTLISTED]
    if rest:
        lines += ["", "Not shortlisted:"]
        lines += [f"  [{r.status}] {r.idea.name}: {'; '.join(r.reasons)}" for r in rest]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Rank candidate product ideas with a weighted 0-100 score.")
    ap.add_argument("csv", help="candidates CSV (see sample_ideas.csv)")
    ap.add_argument("--rules", help="JSON file overriding the default rules")
    ap.add_argument("--top", type=int, help="show only the top N shortlisted ideas")
    ap.add_argument("--json", action="store_true", help="print machine-readable JSON instead of a table")
    args = ap.parse_args(argv)
    try:
        rules = load_rules(args.rules)
        results = score_ideas(read_csv(args.csv), rules)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps([r.as_dict() for r in rank(results)], indent=2))
    else:
        print(format_report(results, rules, args.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
