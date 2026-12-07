# pipelines

Quality gates that run **before** a product is built or listed, so mistakes are caught while they are
still cheap to fix. Pure standard library, Python 3.11+.

## lint_listing.py

Validates a listing spec (JSON) and reports `error` and `warning` issues. The exit code makes it
usable in a script or CI job: `0` clean, `1` at least one error (or any issue with `--strict`),
`2` unreadable input.

| Area | Errors | Warnings |
|---|---|---|
| Title | more than 14 words or 140 characters, repeated words, filler such as "instant download", price or sale wording | subjective words ("best", "perfect"), no `\|` `:` `,` separators |
| Tags | more than 13, longer than 20 characters, duplicates (case and spacing insensitive) | fewer than 13, single-word tags, filler tags |
| Banned text (title, tags, description) | medical or outcome claims (cure, treat, diagnose, "clinically proven"), protected brand and character names | |
| Description | no AI-disclosure line | fewer than 250 words |
| Price | not on the price ladder | |
| Assets | fewer than 10 images, more than 5 digital files | counts not provided |

```bash
python pipelines/lint_listing.py pipelines/sample_spec.json
# PASS: 0 error(s), 0 warning(s)

python pipelines/lint_listing.py pipelines/sample_spec.json --json --strict
python pipelines/lint_listing.py my_spec.json --rules my_rules.json
```

Every threshold, the price ladder, the medical-claim patterns and the trademark list are plain data in
`DEFAULT_RULES`. A partial JSON file passed with `--rules` overrides only what it names. The price
ladder and trademark list in this template are invented examples; replace them with your own.

The word lists are intentionally strict. A false positive costs a rewrite; a missed medical claim
can cost a listing or an account.

## Spec format

```json
{"title": "...", "tags": ["13 strings, max 20 chars each"], "description": "...",
 "price": 3.99, "image_count": 10, "file_count": 3}
```

`sample_spec.json` is a complete, passing example. Its content is invented.

## Tests

```bash
python -m unittest discover -s pipelines -p "test_*.py"
```

## Related note

`svg_chart_to_pdf.md` describes the no-AI line for turning SVG templates into printable PDFs.
