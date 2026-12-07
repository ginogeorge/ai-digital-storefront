"""Tests for score.py. Run from the repo root:
    python -m unittest discover -s idea-engine -p "test_*.py"
"""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score as S

HERE = Path(__file__).parent
RULES = S.load_rules()


def idea(**kw) -> S.Idea:
    base = dict(name="x", searches_30d=550, competing=500, cvr_band=2, line_fit="fits_line")
    base.update(kw)
    return S.Idea(**base)


def one(**kw) -> S.Result:
    return S.score_ideas([idea(**kw)], RULES)[0]


class Rules(unittest.TestCase):
    def test_default_weights_sum_to_100(self):
        self.assertEqual(sum(RULES["weights"].values()), 100)

    def test_rules_json_matches_defaults(self):
        on_disk = json.loads((HERE / "rules.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk, S.DEFAULT_RULES)

    def test_partial_override_is_merged(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"
            p.write_text(json.dumps({"demand": {"search_floor": 500}}), encoding="utf-8")
            r = S.load_rules(p)
        self.assertEqual(r["demand"]["search_floor"], 500)
        self.assertEqual(r["demand"]["search_ceiling"], 2000)   # untouched

    def test_bad_weights_rejected(self):
        bad = {"weights": {"demand": 50, "competition": 25, "conversion": 15,
                           "season": 10, "line_fit": 10, "build_cost": 10}}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"
            p.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                S.load_rules(p)


class Gate(unittest.TestCase):
    def test_clean_idea_is_shortlisted(self):
        self.assertEqual(one().status, S.SHORTLISTED)

    def test_ip_and_child_safety_reject_even_with_great_demand(self):
        self.assertEqual(one(ip_risk=True, searches_30d=5000).status, S.REJECTED)
        self.assertEqual(one(child_safety_risk=True, searches_30d=5000).status, S.REJECTED)

    def test_hard_reject_beats_watch(self):
        r = one(ip_risk=True, searches_30d=10)       # also fails demand
        self.assertEqual(r.status, S.REJECTED)
        self.assertTrue(any("IP" in x for x in r.reasons))

    def test_duplicate_and_no_line_fit_reject(self):
        self.assertEqual(one(duplicate=True).status, S.REJECTED)
        self.assertEqual(one(line_fit="none").status, S.REJECTED)

    def test_low_demand_is_watch_not_reject(self):
        self.assertEqual(one(searches_30d=100).status, S.WATCH)

    def test_web_demand_alone_can_pass(self):
        self.assertEqual(one(searches_30d=50, web_searches_mo=3000).status, S.SHORTLISTED)

    def test_seasonal_slot_passes_without_search_volume(self):
        self.assertEqual(one(searches_30d=40, weeks_to_live_by=6).status, S.SHORTLISTED)

    def test_season_passed_goes_to_watch(self):
        r = one(weeks_to_live_by=-2)
        self.assertEqual(r.status, S.WATCH)
        self.assertIn("season passed", r.reasons[0])

    def test_seasonal_too_early_gets_no_exemption(self):
        self.assertEqual(one(searches_30d=40, weeks_to_live_by=30).status, S.WATCH)


class Scoring(unittest.TestCase):
    def test_worked_example_demand(self):
        # 550 searches: 30 * log(550/150) / log(2000/150) = 15.05
        self.assertAlmostEqual(one().components["demand"], 15.05, places=2)

    def test_demand_floor_and_ceiling(self):
        self.assertEqual(one(searches_30d=149).components["demand"], 0)
        self.assertEqual(one(searches_30d=2000).components["demand"], 30)
        self.assertEqual(one(searches_30d=90000).components["demand"], 30)

    def test_demand_takes_the_better_source(self):
        both = one(searches_30d=200, web_searches_mo=20000).components["demand"]
        self.assertEqual(both, 30)

    def test_conversion_scales_with_band(self):
        self.assertEqual(one(cvr_band=4).components["conversion"], 15)
        self.assertEqual(one(cvr_band=2).components["conversion"], 7.5)
        r = one(cvr_band=None)
        self.assertEqual(r.components["conversion"], 0)
        self.assertIn("conversion unverified", r.flags)

    def test_season_points(self):
        self.assertEqual(one(weeks_to_live_by=6).components["season"], 10)
        self.assertEqual(one().components["season"], 5)
        self.assertEqual(one(weeks_to_live_by=2).components["season"], 3)

    def test_line_fit_and_build_cost_points(self):
        self.assertEqual(one(line_fit="fills_gap").components["line_fit"], 10)
        self.assertEqual(one().components["line_fit"], 5)
        self.assertEqual(one(ai_images=0).components["build_cost"], 10)
        self.assertEqual(one(ai_images=15).components["build_cost"], 6)
        self.assertEqual(one(ai_images=16).components["build_cost"], 2)

    def test_missing_competition_data_is_flagged_and_scores_zero(self):
        r = one(competing=None)
        self.assertEqual(r.components["competition"], 0)
        self.assertIn("competition unverified", r.flags)

    def test_competition_uses_pool_quartiles(self):
        pool = [idea(name=f"i{n}", competing=c) for n, c in enumerate([100, 300, 600, 1200, 5000])]
        res = S.score_ideas(pool, RULES)
        by_name = {r.idea.name: r.components["competition"] for r in res}
        self.assertEqual(by_name["i0"], 25)      # lowest ratio, best band
        self.assertEqual(by_name["i4"], 0)       # highest ratio, worst band
        self.assertGreater(by_name["i1"], by_name["i3"])

    def test_small_pool_uses_fallback_cuts(self):
        self.assertEqual(S.competition_cuts([idea()], RULES), (0.5, 1.0, 2.0))

    def test_total_never_exceeds_100(self):
        best = one(searches_30d=5000, competing=10, cvr_band=4, weeks_to_live_by=6,
                   line_fit="fills_gap", ai_images=0)
        self.assertLessEqual(best.score, 100)
        self.assertGreater(best.score, 90)


class Ranking(unittest.TestCase):
    def test_order_is_shortlist_then_watch_then_rejected(self):
        res = S.score_ideas([idea(name="r", ip_risk=True), idea(name="w", searches_30d=50),
                             idea(name="a"), idea(name="b", searches_30d=1500)], RULES)
        self.assertEqual([r.idea.name for r in S.rank(res)], ["b", "a", "w", "r"])


class SampleFile(unittest.TestCase):
    def test_sample_csv_parses_and_meets_the_shortlist_target(self):
        results = S.score_ideas(S.read_csv(HERE / "sample_ideas.csv"), RULES)
        status = {r.idea.name: r.status for r in results}
        self.assertEqual(len(results), 10)
        self.assertGreaterEqual(sum(s == S.SHORTLISTED for s in status.values()), RULES["min_shortlist"])
        self.assertEqual(status["superhero-style reward chart"], S.REJECTED)
        self.assertEqual(status["spring chore list"], S.WATCH)

    def test_bad_line_fit_value_is_an_error(self):
        with self.assertRaises(ValueError):
            S.parse_ideas([{"idea": "x", "line_fit": "maybe"}])

    def test_missing_idea_name_is_an_error(self):
        with self.assertRaises(ValueError):
            S.parse_ideas([{"idea": " "}])


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = S.main([str(a) for a in args])
        return code, buf.getvalue()

    def test_table_output(self):
        code, out = self.run_cli(HERE / "sample_ideas.csv", "--top", "3")
        self.assertEqual(code, 0)
        self.assertIn("7 of 10 ideas pass the gate", out)
        self.assertEqual(out.count("\n 3  "), 1)
        self.assertNotIn("\n 4  ", out)

    def test_json_output(self):
        code, out = self.run_cli(HERE / "sample_ideas.csv", "--json")
        data = json.loads(out)
        self.assertEqual((code, len(data), data[0]["status"]), (0, 10, S.SHORTLISTED))

    def test_missing_file_returns_2(self):
        err = io.StringIO()
        from contextlib import redirect_stderr
        with redirect_stderr(err):
            self.assertEqual(S.main(["does_not_exist.csv"]), 2)

    def test_shortfall_message(self):
        code, out = self.run_cli(HERE / "sample_ideas.csv", "--rules", self._strict_rules())
        self.assertIn("Shortfall", out)

    def _strict_rules(self):
        d = tempfile.mkdtemp()
        p = Path(d) / "r.json"
        p.write_text(json.dumps({"demand": {"search_floor": 1000}}), encoding="utf-8")
        return p


if __name__ == "__main__":
    unittest.main()
