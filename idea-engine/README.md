# idea-engine

Decide what to build next with numbers instead of gut feeling. `score.py` reads a CSV of candidate
product ideas, applies hard-reject rules, scores what remains from 0 to 100, and prints a ranked
shortlist. Pure standard library, Python 3.11+.

## How it decides

**1. Gate (hard rules).** Each idea ends up in exactly one bucket:

| Bucket | Why |
|---|---|
| `rejected` | Looks like a protected character or brand, carries a child-safety risk, duplicates an existing listing, or fits no product line. IP and child-safety rejections can never be overridden, even when demand is excellent. |
| `watch` | Not rejected, but not ready: demand is below the floor, or the seasonal deadline has passed (revisit next year). |
| `shortlisted` | Passed the gate. Ranked by score. |

**2. Score (0-100).** Weights are configurable and must sum to 100.

| Component | Max | How it is computed |
|---|---|---|
| Demand | 30 | Log scale between a floor and a ceiling. Takes the better of marketplace searches (150 to 2,000 per 30 days) and web searches (1,000 to 20,000 per month). |
| Competition | 25 | `competing listings / searches`, banded by the quartiles of the candidate pool (best quartile gets full points). Falls back to fixed cut points when the pool has fewer than 4 usable rows. Missing data scores 0 and is flagged. |
| Conversion | 15 | Evidence band 0 to 4 (for example from a past test), scaled linearly. |
| Season | 10 | 4 to 10 weeks before the deadline scores full points, evergreen half, and a deadline under 4 weeks away a little. |
| Line fit | 10 | Full points when the idea fills a gap in a product line, half when it merely fits one. |
| Build cost | 10 | Fewer generated images means a cheaper build: 0 images full, up to 15 mostly, more than 15 little. |

Worked example: 550 searches in 30 days gives `30 * log10(550/150) / log10(2000/150) = 15.05` demand points.

If fewer ideas pass than `min_shortlist` (default 7), the report says so. The answer is to add
candidates, never to lower the gate.

## Run it

```bash
python idea-engine/score.py idea-engine/sample_ideas.csv
python idea-engine/score.py idea-engine/sample_ideas.csv --top 3
python idea-engine/score.py idea-engine/sample_ideas.csv --json
python idea-engine/score.py idea-engine/sample_ideas.csv --rules idea-engine/rules.json
```

Sample output (invented data):

```
7 of 10 ideas pass the gate

 #  idea                         score    dem  comp  conv  seas   fit  cost  flags
 1  back to school schedule       68.3   19.1  13.0  11.2  10.0   5.0  10.0
 2  chore chart                   66.0   28.8   6.0  11.2   5.0   5.0  10.0
 ...
Not shortlisted:
  [watch] spring chore list: season passed; revisit next year
  [rejected] superhero-style reward chart: IP look-alike risk (never overridable)
```

## Input columns

`idea`, `searches_30d`, `web_searches_mo`, `competing_listings`, `cvr_band` (0-4),
`weeks_to_live_by` (blank = evergreen, negative = deadline passed), `line_fit`
(`fills_gap`, `fits_line`, `none`), `ai_images`, `ip_risk`, `child_safety_risk`, `duplicate`
(`yes`/`no`). Lines starting with `#` are comments. **All numbers in `sample_ideas.csv` are invented.**

## Tuning

Every threshold lives in `DEFAULT_RULES` in `score.py`, mirrored in `rules.json`. Pass `--rules` with a
partial JSON file to override only what you need, for example `{"demand": {"search_floor": 300}}`.
A test keeps `rules.json` and the defaults identical.

## Tests

```bash
python -m unittest discover -s idea-engine -p "test_*.py"
```

Inspired by the idea engine behind the SensorySketchHub storefront.
