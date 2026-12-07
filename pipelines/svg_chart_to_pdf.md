# The no-AI line: SVG template to printable PDF

Some products should not need an image model at all. Charts, checklists, planners and trackers are
layout problems, and layout is deterministic: the same input must give the same file, every time,
at zero generation cost.

## Idea

```
data (JSON/CSV)  ->  SVG template  ->  PDF page(s)  ->  checks  ->  files for the listing
```

1. **Template.** An SVG file with named placeholders (`{{title}}`, `{{row_1}}` ...) or a small Python
   function that returns an SVG string. Use fixed page geometry (for example 816 x 1056 px for US Letter
   and 794 x 1123 px for A4) so output never depends on the viewer.
2. **Fill.** Plain `str.format` or `string.Template`. Escape text with `xml.sax.saxutils.escape`.
   Cards and rows are generated in a loop, so a 12-step chart and a 6-step chart share one template.
3. **Variants from one source.** The same data produces a standard version, a low-ink version
   (greyscale, lighter fills), a high-contrast version and a large-print version by swapping a style
   block, not by redrawing.
4. **Render to PDF.** Any SVG-capable renderer works. No Python package is required if a command-line
   tool is installed:
   - a headless Chromium: `chromium --headless --print-to-pdf=out.pdf file.svg`
   - Inkscape: `inkscape file.svg --export-type=pdf --export-filename=out.pdf`
   - or, when a Python dependency is acceptable, `cairosvg.svg2pdf(url="file.svg", write_to="out.pdf")`
5. **Check.** Count pages, confirm the file opens, confirm the page size, and compare ink coverage of
   the low-ink variant against the standard one. Feed the verified counts into the listing spec so the
   description never promises a page that does not exist (see `lint_listing.py`).

## Why bother

- **Cost:** zero per-image generation spend and no rate limits.
- **Consistency:** fonts, spacing and colours are identical across a whole product line.
- **Honesty:** when no AI touched the artwork, the listing says so; when it did, the AI-disclosure
  line is required by the linter.
- **Testability:** a template plus data is easy to unit-test; a prompt is not.

## Minimal sketch

```python
from pathlib import Path
from xml.sax.saxutils import escape

PAGE = '<svg xmlns="http://www.w3.org/2000/svg" width="816" height="1056">{body}</svg>'

def checklist_svg(title: str, steps: list[str]) -> str:
    rows = "".join(
        f'<rect x="60" y="{150 + i * 70}" width="32" height="32" fill="none" stroke="#333"/>'
        f'<text x="110" y="{175 + i * 70}" font-size="24">{escape(s)}</text>'
        for i, s in enumerate(steps))
    head = f'<text x="60" y="90" font-size="40" font-weight="bold">{escape(title)}</text>'
    return PAGE.format(body=head + rows)

Path("checklist.svg").write_text(checklist_svg("Morning routine", ["Wake up", "Brush teeth"]), encoding="utf-8")
```
