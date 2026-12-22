"""Live GitHub GFM Server + pdflatex verification across all repository Markdown files."""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tests.test_markdown_math import (  # noqa: E402
    CURRENCY_TRAP_RE,
    DOC_FILES,
    RAW_LATEX_RE,
    MathSpan,
    compile_math_spans_with_pdflatex,
    strip_markdown_code,
    validate_math_body,
)

# Check for literal `$` pairs on the same line (never matching across newlines)
DOLLAR_PAIR_RE = re.compile(r"\$\$|\$[^$\s\n][^$\n]*\$")
CURRENCY_COLLISION_RE = re.compile(r"^\d[\d,]*(?:\.\d+)?\s+(?:vs|to|and|or)\b", re.I)


class _GFMHtmlAuditParser(HTMLParser):
    """Parse rendered GitHub GFM HTML to audit math-renderer spans, raw text, and tables."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.math_depth = 0
        self.code_depth = 0
        self.cur_math_attrs: dict[str, str | None] = {}
        self.cur_math_parts: list[str] = []
        self.cur_math_nested_tags: list[str] = []

        self.math_renderers: list[tuple[dict[str, str | None], str, list[str]]] = []
        self.outside_text_chunks: list[str] = []

        # Table structure tracking (supports nested tables cleanly via stack)
        self.table_stack: list[dict[str, object]] = []
        self.completed_tables: list[dict[str, object]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "math-renderer":
            self.math_depth += 1
            if self.math_depth == 1:
                self.cur_math_attrs = attr_map
                self.cur_math_parts = []
                self.cur_math_nested_tags = []
            else:
                self.cur_math_nested_tags.append(tag)
            return

        if self.math_depth > 0:
            self.cur_math_nested_tags.append(tag)
            return

        if tag in ("code", "pre"):
            self.code_depth += 1

        if tag == "table":
            self.table_stack.append(
                {
                    "section": None,
                    "header_cols": 0,
                    "body_rows": [],
                    "cur_row_cells": None,
                }
            )
        elif self.table_stack:
            tbl = self.table_stack[-1]
            if tag in ("thead", "tbody"):
                tbl["section"] = tag
            elif tag == "tr":
                tbl["cur_row_cells"] = 0
            elif tag in ("th", "td") and tbl["cur_row_cells"] is not None:
                tbl["cur_row_cells"] = int(tbl["cur_row_cells"]) + 1  # type: ignore[arg-type]

    def handle_endtag(self, tag: str) -> None:
        if tag == "math-renderer":
            if self.math_depth == 1:
                self.math_renderers.append(
                    (
                        self.cur_math_attrs,
                        "".join(self.cur_math_parts),
                        list(self.cur_math_nested_tags),
                    )
                )
            self.math_depth = max(0, self.math_depth - 1)
            return

        if self.math_depth > 0:
            return

        if tag in ("code", "pre"):
            self.code_depth = max(0, self.code_depth - 1)

        if self.table_stack:
            tbl = self.table_stack[-1]
            if tag in ("thead", "tbody"):
                tbl["section"] = None
            elif tag == "tr" and tbl["cur_row_cells"] is not None:
                cnt = int(tbl["cur_row_cells"])  # type: ignore[arg-type]
                if tbl["section"] == "thead":
                    tbl["header_cols"] = cnt
                elif tbl["section"] == "tbody":
                    body_rows: list[int] = tbl["body_rows"]  # type: ignore[assignment]
                    body_rows.append(cnt)
                tbl["cur_row_cells"] = None
            elif tag == "table":
                self.completed_tables.append(self.table_stack.pop())

    def handle_data(self, data: str) -> None:
        if self.math_depth > 0:
            self.cur_math_parts.append(data)
        elif self.code_depth == 0:
            self.outside_text_chunks.append(data)

    def handle_entityref(self, name: str) -> None:
        token = f"&{name};"
        if self.math_depth > 0:
            self.cur_math_parts.append(token)
        elif self.code_depth == 0:
            self.outside_text_chunks.append(html.unescape(token))

    def handle_charref(self, name: str) -> None:
        token = f"&#{name};"
        if self.math_depth > 0:
            self.cur_math_parts.append(token)
        elif self.code_depth == 0:
            self.outside_text_chunks.append(html.unescape(token))


def render_via_github_gfm(md_path: Path) -> str:
    """Render a Markdown file using GitHub's live GFM server endpoint."""
    proc = subprocess.run(
        ["gh", "api", "markdown", "-X", "POST", "-F", f"text=@{md_path}", "-f", "mode=gfm"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"gh api markdown failed for {md_path}: {proc.stderr.strip()}")
    return proc.stdout


def audit_gfm_html(rel_path: str, rendered_html: str) -> tuple[list[MathSpan], list[str]]:
    """Inspect rendered GFM HTML for all rendering, table, math, and currency defects."""
    parser = _GFMHtmlAuditParser()
    parser.feed(rendered_html)
    parser.close()

    errors: list[str] = []
    spans: list[MathSpan] = []

    # (a) Unrendered raw LaTeX outside <math-renderer> and <code>/<pre>
    outside_text = "".join(parser.outside_text_chunks)
    for m in RAW_LATEX_RE.finditer(outside_text):
        snippet = outside_text[max(0, m.start() - 25) : m.end() + 25].replace("\n", " ")
        errors.append(f"{rel_path}: raw LaTeX outside math/code: {m.group(0)!r} in ...{snippet!r}...")

    # (b) Unrendered $ math delimiters outside <math-renderer> and <code>/<pre>
    for m in DOLLAR_PAIR_RE.finditer(outside_text):
        tok = m.group(0)
        # Allow two distinct currency tokens separated by spaces/text if no math intent;
        # Wait: `$1.38 vs $1.47` does NOT match `$[^$\s][^$]*$`? Actually it DOES match `$1.38 vs $`!
        # Let's distinguish legitimate spaced currency `$1.38 ... $1.47` vs unrendered math `$x+1$`.
        if tok != "$$" and re.match(r"^\$[0-9][0-9,]*(?:\.[0-9]+)?\s+.*\$$", tok):
            # Two bare USD values on the same line: check if there's an even number or math-like chars
            if re.search(r"[\\^_{}]", tok):
                errors.append(f"{rel_path}: unrendered '$' math outside <math-renderer>: {tok!r}")
        else:
            errors.append(f"{rel_path}: unrendered '$' math delimiter outside <math-renderer>: {tok!r}")

    # (c), (d), (f) Check every <math-renderer> span
    for idx, (attrs, raw_body, nested_tags) in enumerate(parser.math_renderers, start=1):
        css_class = attrs.get("class") or ""
        # GitHub GFM double-escapes HTML entities inside <math-renderer>
        unescaped = html.unescape(html.unescape(raw_body)).strip()

        if "js-inline-math" in css_class and unescaped.startswith("$$"):
            errors.append(f"{rel_path}: inline <math-renderer> starts with '$$': {unescaped[:60]!r}")

        if nested_tags:
            errors.append(
                f"{rel_path}: HTML tags {nested_tags} nested inside <math-renderer>: {unescaped[:60]!r}"
            )

        is_display = "js-display-math" in css_class or (
            unescaped.startswith("$$") and unescaped.endswith("$$")
        )
        if unescaped.startswith("$$") and unescaped.endswith("$$") and len(unescaped) >= 4:
            inner = unescaped[2:-2].strip()
        elif unescaped.startswith("$") and unescaped.endswith("$") and len(unescaped) >= 2:
            inner = unescaped[1:-1].strip()
        else:
            inner = unescaped
            errors.append(f"{rel_path}: <math-renderer> missing outer $ delimiters: {unescaped[:60]!r}")

        if CURRENCY_TRAP_RE.match(inner) or CURRENCY_COLLISION_RE.match(inner):
            errors.append(f"{rel_path}: <math-renderer> wrapped currency text: {unescaped[:60]!r}")

        span = MathSpan(source_file=rel_path, line=idx, is_display=is_display, body=inner)
        spans.append(span)
        errors.extend(validate_math_body(span, check_cmark_escapes=False))

    # (e) Broken Markdown tables: <td> count in every <tbody> <tr> must match <th> count
    for t_idx, tbl in enumerate(parser.completed_tables, start=1):
        h_cols = int(tbl["header_cols"])  # type: ignore[arg-type]
        body_rows: list[int] = tbl["body_rows"]  # type: ignore[assignment]
        for r_idx, c_cnt in enumerate(body_rows, start=1):
            if c_cnt != h_cols:
                errors.append(
                    f"{rel_path}: table #{t_idx} row #{r_idx} has {c_cnt} <td> cells != {h_cols} <th> headers"
                )

    return spans, errors


def main() -> int:
    if not shutil.which("gh"):
        print("ERROR: gh CLI not found", file=sys.stderr)
        return 2

    total_errors = 0
    all_spans: list[MathSpan] = []

    for rel in DOC_FILES:
        md_path = PROJECT_ROOT / rel
        rendered = render_via_github_gfm(md_path)
        spans, gfm_errors = audit_gfm_html(rel, rendered)
        tex_errors = compile_math_spans_with_pdflatex(spans)
        combined = gfm_errors + tex_errors
        all_spans.extend(spans)
        total_errors += len(combined)
        print(f"[{rel}] math_spans={len(spans)} errors={len(combined)}")
        for err in combined:
            print(f"  - {err}")

    # Also scan benchmarks/**/*.md for stray LaTeX
    bench_errors = 0
    bench_root = PROJECT_ROOT / "benchmarks"
    if bench_root.is_dir():
        for md_path in sorted(bench_root.rglob("*.md")):
            raw = md_path.read_text(encoding="utf-8")
            for line_no, line in strip_markdown_code(raw):
                if "$$" in line or RAW_LATEX_RE.search(line):
                    bench_errors += 1
                    print(f"[BENCH] {md_path.relative_to(PROJECT_ROOT)}:{line_no}: stray LaTeX")
    print(f"[benchmarks/**/*.md] stray_latex_errors={bench_errors}")
    total_errors += bench_errors

    print(
        f"SUMMARY: doc_files={len(DOC_FILES)} total_math_renderer_spans={len(all_spans)} total_errors={total_errors}"
    )
    return 0 if total_errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
