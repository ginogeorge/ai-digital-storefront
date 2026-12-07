"""Tests for lint_listing.py. Run from the repo root:
    python -m unittest discover -s pipelines -p "test_*.py"
"""
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lint_listing as L

HERE = Path(__file__).parent
GOOD = json.loads((HERE / "sample_spec.json").read_text(encoding="utf-8"))


def spec(**kw):
    s = copy.deepcopy(GOOD)
    s.update(kw)
    return s


def msgs(s, field=None, level=None):
    return [i.message for i in L.lint(s) if (field is None or i.field == field) and (level is None or i.level == level)]


class SampleSpec(unittest.TestCase):
    def test_sample_spec_is_clean(self):
        self.assertEqual(L.lint(GOOD), [])


class Title(unittest.TestCase):
    def test_missing_title(self):
        self.assertTrue(msgs(spec(title=""), "title", L.ERROR))

    def test_too_many_words(self):
        self.assertTrue(any("words" in m for m in msgs(spec(title=" ".join(f"w{i}" for i in range(15))), "title", L.ERROR)))
        self.assertFalse(any("words" in m for m in msgs(spec(title="a1 b2 c3 | d4 e5"), "title", L.ERROR)))

    def test_too_many_characters(self):
        self.assertTrue(any("characters" in m for m in msgs(spec(title="x" * 141), "title", L.ERROR)))

    def test_repeated_words_ignore_stopwords_and_case(self):
        self.assertTrue(any("repeated" in m for m in msgs(spec(title="Chore Chart | chore planner"), "title", L.ERROR)))
        self.assertFalse(any("repeated" in m for m in msgs(spec(title="Cards for Kids | Games for Teens"), "title", L.ERROR)))

    def test_filler_and_price_wording(self):
        self.assertTrue(any("filler" in m for m in msgs(spec(title="Chore Chart | Instant Download"), "title", L.ERROR)))
        for t in ("Chore Chart | $3 only", "Chore Chart | 20% off", "Chore Chart | big sale"):
            self.assertTrue(any("price" in m for m in msgs(spec(title=t), "title", L.ERROR)), t)

    def test_subjective_words_and_separators_warn(self):
        w = msgs(spec(title="Best Chore Chart"), "title", L.WARNING)
        self.assertEqual(len(w), 2)


class Tags(unittest.TestCase):
    def test_more_than_13_is_an_error_fewer_is_a_warning(self):
        self.assertTrue(msgs(spec(tags=GOOD["tags"] + ["one more tag"]), "tags", L.ERROR))
        self.assertTrue(msgs(spec(tags=GOOD["tags"][:10]), "tags", L.WARNING))
        self.assertFalse(msgs(spec(tags=GOOD["tags"][:10]), "tags", L.ERROR))

    def test_tag_length_limit_is_20(self):
        ok = GOOD["tags"][:12] + ["a" * 9 + " " + "b" * 10]          # exactly 20
        bad = GOOD["tags"][:12] + ["a" * 10 + " " + "b" * 10]         # 21
        self.assertFalse(msgs(spec(tags=ok), "tags", L.ERROR))
        self.assertTrue(any("21 characters" in m for m in msgs(spec(tags=bad), "tags", L.ERROR)))

    def test_duplicates_are_case_and_space_insensitive(self):
        tags = GOOD["tags"][:12] + ["Kids  Checklist"]
        self.assertTrue(any("duplicate" in m for m in msgs(spec(tags=tags), "tags", L.ERROR)))

    def test_single_word_and_filler_tags_warn(self):
        tags = GOOD["tags"][:11] + ["checklist", "digital download"]
        w = msgs(spec(tags=tags), "tags", L.WARNING)
        self.assertEqual(len(w), 2)

    def test_wrong_type(self):
        self.assertTrue(msgs(spec(tags="a, b"), "tags", L.ERROR))


class BannedWords(unittest.TestCase):
    def test_medical_claims_in_every_field(self):
        for word in ("cure", "treats", "diagnose", "clinically proven", "therapist-designed"):
            self.assertTrue(msgs(spec(description=GOOD["description"] + f" It can {word} anxiety."), "description", L.ERROR), word)
        self.assertTrue(msgs(spec(title="Chore Chart | helps cure chaos"), "title", L.ERROR))
        self.assertTrue(msgs(spec(tags=GOOD["tags"][:12] + ["treatment cards"]), "tags", L.ERROR))

    def test_word_boundaries_avoid_false_hits(self):
        self.assertFalse(msgs(spec(description=GOOD["description"] + " Securely packed, accurate, curious minds."), None, L.ERROR))

    def test_trademarks(self):
        self.assertTrue(any("brand" in m for m in msgs(spec(title="Bluey Chore Chart | Kids Planner"), "title", L.ERROR)))
        self.assertTrue(any("paw patrol" in m for m in msgs(spec(description=GOOD["description"] + " Great for Paw Patrol fans."), "description", L.ERROR)))


class Description(unittest.TestCase):
    def test_ai_disclosure_required(self):
        d = GOOD["description"].replace("AI image generator", "paintbrush")
        self.assertTrue(any("AI-disclosure" in m for m in msgs(spec(description=d), "description", L.ERROR)))

    def test_short_description_warns(self):
        s = spec(description="Made with an AI image generator. Short text.")
        self.assertFalse(msgs(s, "description", L.ERROR))
        self.assertTrue(msgs(s, "description", L.WARNING))

    def test_missing_description(self):
        self.assertTrue(msgs(spec(description=" "), "description", L.ERROR))


class Price(unittest.TestCase):
    def test_ladder(self):
        for p in (2.99, 5.49, "7.99", 11.99):
            self.assertFalse(msgs(spec(price=p), "price"), p)
        for p in (4.99, 0, 12):
            self.assertTrue(msgs(spec(price=p), "price", L.ERROR), p)

    def test_missing_or_text_price(self):
        s = spec()
        del s["price"]
        self.assertTrue(msgs(s, "price", L.ERROR))
        self.assertTrue(msgs(spec(price="cheap"), "price", L.ERROR))


class Assets(unittest.TestCase):
    def test_image_and_file_limits(self):
        self.assertTrue(msgs(spec(image_count=9), "images", L.ERROR))
        self.assertTrue(msgs(spec(file_count=6), "files", L.ERROR))
        self.assertFalse(msgs(spec(image_count=10, file_count=5), None, L.ERROR))

    def test_missing_counts_warn(self):
        s = spec()
        del s["image_count"], s["file_count"]
        self.assertEqual(len(msgs(s, None, L.WARNING)), 2)


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = L.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def write(self, data):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = Path(d.name) / "s.json"
        p.write_text(json.dumps(data), encoding="utf-8")
        return p

    def test_clean_spec_exits_0(self):
        code, out, _ = self.run_cli(HERE / "sample_spec.json")
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)

    def test_error_exits_1(self):
        code, out, _ = self.run_cli(self.write(spec(price=4.99)))
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)

    def test_strict_turns_warnings_into_failures(self):
        p = self.write(spec(tags=GOOD["tags"][:10]))
        self.assertEqual(self.run_cli(p)[0], 0)
        self.assertEqual(self.run_cli(p, "--strict")[0], 1)

    def test_unreadable_input_exits_2(self):
        self.assertEqual(self.run_cli("no_such_file.json")[0], 2)
        p = self.write([1, 2])
        self.assertEqual(self.run_cli(p)[0], 2)

    def test_json_output(self):
        _, out, _ = self.run_cli(self.write(spec(price=4.99)), "--json")
        data = json.loads(out)
        self.assertEqual(data[0]["field"], "price")

    def test_errors_sorted_before_warnings(self):
        issues = L.lint(spec(price=4.99, title="Best Chore Chart"))
        levels = [i.level for i in issues]
        self.assertEqual(levels, sorted(levels, key=lambda x: x != L.ERROR))


if __name__ == "__main__":
    unittest.main()
