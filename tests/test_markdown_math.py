"""Static and pdflatex verification of GitHub Flavored Markdown (GFM) LaTeX rendering.

Runs completely offline (no network calls) inside ``unittest`` and validates:
1. All 7 documentation/report Markdown files render cleanly under GFM math rules:
   - Display equations use standalone ``$$\\n...\\n$$`` blocks surrounded by blank lines.
   - Balanced ``$$`` / ``$`` delimiters and balanced ``{`` / ``}`` braces in every math span.
   - No pipe ``|`` characters inside math spans on Markdown table rows.
   - No inline ``$...$`` nested inside ``*...*`` / ``**...**`` emphasis spans.
   - No ``2+`` unescaped ``_`` inside a single inline ``$...$`` span (cmark-gfm parses ``_..._`` as ``<em>``).
   - No CommonMark-stripped backslash punctuation inside math (``\\!``, ``\\,``, ``\\;``, ``\\{``, ``\\}``, ``\\|``, ``\\_``, ``\\%``, ``\\&``).
   - No unescaped ``_`` inside ``\\text{...}``, ``\\mathrm{...}``, ``\\mathbf{...}``.
   - No currency ``$0.00$`` traps or unrendered raw LaTeX macros outside math/code.
   - No MathJax-unsupported macros (e.g. ``\\textsc``, ``\\xspace``).
   - Every extracted math expression compiles with 0 errors under ``pdflatex`` (when installed).
2. ``benchmarks/**/*.md`` contains no stray or broken LaTeX commands.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DOC_FILES: tuple[str, ...] = (
    "README.md",
    "ARCHITECTURE.md",
    "protocol.md",
    "docs/upstream_map.md",
    "docs/V3_THEORY_AND_PROOFS.md",
    "results/FINAL_RESEARCH_REPORT_V1_V3.md",
    "results/MVP_RESEARCH_REPORT.md",
)

RAW_LATEX_RE = re.compile(
    r"(?:\\(?:Delta|tau|Phi|alpha|beta|gamma|lambda|epsilon|sigma|sum|frac|sqrt|"
    r"le|ge|times|to|approx|in|subset|mathbb|mathcal|mathrm|mathbf|lvert|rvert|"
    r"lbrace|rbrace|lVert|rVert|mid|arg|max|min|emptyset|neq|pm|cdot|big)\b|\\text\{|\\[!;,])"
)

UNSUPPORTED_MATHJAX_RE = re.compile(
    r"(?:\\!|\\(?:textsc|xspace|mathbbm|mathscr|xrightarrow|xleftarrow)\b)"
)

CMARK_STRIPPED_ESC_RE = re.compile(r"(?<!\\)\\[!;,{}|_&%]")

CURRENCY_TRAP_RE = re.compile(r"^\d[\d,]*\.\d{2}$")

TEXT_CMD_RE = re.compile(r"\\(?:text|mathrm|mathbf)\s*\{")


@dataclass(frozen=True)
class MathSpan:
    """A math expression extracted from Markdown source or rendered GFM HTML."""

    source_file: str
    line: int
    is_display: bool
    body: str


def strip_markdown_code(text: str) -> list[tuple[int, str]]:
    """Return non-code lines as ``(1-based line_no, line_text)`` with inline code masked.

    Fenced code blocks (```` ``` ```` / ``~~~``) are replaced with empty strings on their
    lines; inline code spans (`` `...` ``) are replaced with spaces of equal length so
    line numbers and character positions remain intact.
    """
    lines = text.splitlines()
    out: list[tuple[int, str]] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    for idx, raw_line in enumerate(lines, start=1):
        stripped = raw_line.lstrip(" ")
        indent = len(raw_line) - len(stripped)

        if not in_fence:
            m = re.match(r"^(`{3,}|~{3,})(.*)$", stripped)
            if m and indent <= 3:
                marker = m.group(1)
                rest = m.group(2)
                if marker[0] == "~" or "`" not in rest:
                    in_fence = True
                    fence_char = marker[0]
                    fence_len = len(marker)
                    out.append((idx, ""))
                    continue
        else:
            m_end = re.match(rf"^({re.escape(fence_char)}{{{fence_len},}})\s*$", stripped)
            if m_end and indent <= 3:
                in_fence = False
                fence_char = ""
                fence_len = 0
            out.append((idx, ""))
            continue

        # Mask inline code spans on this line.
        masked = list(raw_line)
        i = 0
        n = len(raw_line)
        while i < n:
            if raw_line[i] == "\\" and i + 1 < n and raw_line[i + 1] == "`":
                i += 2
                continue
            if raw_line[i] == "`":
                tick_start = i
                while i < n and raw_line[i] == "`":
                    i += 1
                tick_len = i - tick_start
                j = i
                closed = False
                while j < n:
                    if raw_line[j] == "`":
                        c_start = j
                        while j < n and raw_line[j] == "`":
                            j += 1
                        if j - c_start == tick_len:
                            for k in range(tick_start, j):
                                masked[k] = "x"
                            i = j
                            closed = True
                            break
                    else:
                        j += 1
                if not closed:
                    i = tick_start + tick_len
            else:
                i += 1
        out.append((idx, "".join(masked)))
    return out


def _is_escaped(s: str, pos: int) -> bool:
    backslashes = 0
    k = pos - 1
    while k >= 0 and s[k] == "\\":
        backslashes += 1
        k -= 1
    return (backslashes % 2) == 1


def _find_emphasis_ranges(line: str, math_ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Return character ranges ``(start, end)`` of ``**...**`` and ``*...*`` outside math spans."""
    chars = list(line)
    for ms, me in math_ranges:
        for k in range(ms, me):
            chars[k] = " "
    masked = "".join(chars)
    ranges: list[tuple[int, int]] = []
    for m in re.finditer(r"(?<!\*)\*\*(?!\s)(.+?)(?<!\s)\*\*(?!\*)", masked):
        ranges.append((m.start(), m.end()))
    for m in re.finditer(r"(?<!\*)\*(?!\*|\s)(.+?)(?<!\s)\*(?!\*)", masked):
        ranges.append((m.start(), m.end()))
    return ranges


def _scan_inline_math_in_line(
    line: str,
    line_no: int,
    source_file: str,
    errors: list[str],
    spans: list[MathSpan],
    non_math_parts: list[str],
) -> None:
    """Parse inline ``$...$`` spans on a single non-display-math line."""
    i = 0
    n = len(line)
    last_emit = 0
    parsed_spans: list[tuple[int, int, MathSpan]] = []

    while i < n:
        if line[i] != "$" or _is_escaped(line, i):
            i += 1
            continue

        if i + 1 < n and line[i + 1] == "$":
            errors.append(f"{source_file}:{line_no}: inline '$$' is not standalone display math")
            i += 2
            continue

        next_ch = line[i + 1] if i + 1 < n else ""
        if next_ch == "" or next_ch.isspace():
            i += 1
            continue

        j = i + 1
        closing = -1
        while j < n:
            if line[j] == "$" and not _is_escaped(line, j):
                if j + 1 < n and line[j + 1] == "$":
                    j += 2
                    continue
                prev_ch = line[j - 1]
                if not prev_ch.isspace():
                    closing = j
                    break
            j += 1

        if closing != -1:
            body = line[i + 1 : closing]
            if next_ch.isdigit() and re.search(r"\s(?:vs|to|and|or|vs\.)\s", body):
                errors.append(
                    f"{source_file}:{line_no}: currency collision inside '$...$': ${body}$"
                )
            elif CURRENCY_TRAP_RE.match(body.strip()):
                errors.append(
                    f"{source_file}:{line_no}: currency trapped in '$...$' (hides '$'): ${body}$"
                )
            non_math_parts.append(line[last_emit:i])
            sp = MathSpan(source_file=source_file, line=line_no, is_display=False, body=body)
            spans.append(sp)
            parsed_spans.append((i, closing + 1, sp))
            last_emit = closing + 1
            i = closing + 1
        else:
            if not re.match(r"^\$[0-9][0-9,]*(?:\.[0-9]+)?\b", line[i:]):
                errors.append(
                    f"{source_file}:{line_no}: unclosed '$' math delimiter near {line[i:i+30]!r}"
                )
            i += 1

    non_math_parts.append(line[last_emit:])
    emph_ranges = _find_emphasis_ranges(line, [(ms, me) for ms, me, _ in parsed_spans])
    for ms, me, sp in parsed_spans:
        for es, ee in emph_ranges:
            if es < ms and me <= ee:
                errors.append(
                    f"{source_file}:{line_no}: inline math '${sp.body}$' nested inside *...*/**...** emphasis (cmark-gfm can drop math)"
                )
                break


def check_text_cmd_underscores(body: str) -> list[str]:
    """Return error descriptions for unescaped or escaped underscores inside \\text/\\mathrm/\\mathbf."""
    problems: list[str] = []
    for m in TEXT_CMD_RE.finditer(body):
        depth = 1
        idx = m.end()
        start = idx
        while idx < len(body) and depth > 0:
            ch = body[idx]
            if ch == "\\" and idx + 1 < len(body):
                if body[idx + 1] == "_":
                    problems.append(
                        f"escaped '\\_' inside {m.group(0).strip()}...}} (cmark-gfm strips backslash)"
                    )
                idx += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            idx += 1
        inner = body[start : idx - 1] if depth == 0 else body[start:]
        for k, ch in enumerate(inner):
            if ch == "_" and not _is_escaped(inner, k):
                problems.append(
                    f"unescaped '_' inside {m.group(0).strip()}{inner}}}"
                )
                break
    return problems


def check_balanced_braces(body: str) -> bool:
    """Return True iff unescaped ``{`` and ``}`` are balanced in ``body``."""
    depth = 0
    i = 0
    n = len(body)
    while i < n:
        if body[i] == "\\" and i + 1 < n:
            i += 2
            continue
        if body[i] == "{":
            depth += 1
        elif body[i] == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def count_emphasis_eligible_underscores(body: str) -> int:
    """Count unescaped ``_`` characters that CommonMark can parse as emphasis (not intraword)."""
    count = 0
    for k, ch in enumerate(body):
        if ch == "_" and not _is_escaped(body, k):
            left_alnum = k > 0 and body[k - 1].isalnum()
            right_alnum = k + 1 < len(body) and body[k + 1].isalnum()
            if not (left_alnum and right_alnum):
                count += 1
    return count


def validate_math_body(span: MathSpan, check_cmark_escapes: bool = True) -> list[str]:
    """Validate a single math expression's LaTeX/MathJax/GFM safety."""
    errs: list[str] = []
    tag = f"{span.source_file}:{span.line}"
    if not span.body.strip():
        errs.append(f"{tag}: empty math expression")
        return errs
    if not check_balanced_braces(span.body):
        errs.append(f"{tag}: unbalanced braces in math: {span.body[:80]!r}")
    for msg in check_text_cmd_underscores(span.body):
        errs.append(f"{tag}: {msg}")
    m_unsup = UNSUPPORTED_MATHJAX_RE.search(span.body)
    if m_unsup:
        errs.append(f"{tag}: unsupported/problematic macro {m_unsup.group(0)!r} in {span.body[:80]!r}")
    if check_cmark_escapes:
        m_esc = CMARK_STRIPPED_ESC_RE.search(span.body)
        if m_esc:
            errs.append(
                f"{tag}: cmark-gfm strips backslash from {m_esc.group(0)!r} in {span.body[:80]!r}"
            )
    if not span.is_display and len(span.body) > 160:
        errs.append(
            f"{tag}: inline math exceeds 160 chars ({len(span.body)} chars; promote to $$ block): ${span.body[:60]}...$"
        )
    if sum(1 for k, ch in enumerate(span.body) if ch == "*" and not _is_escaped(span.body, k)) >= 2:
        errs.append(
            f"{tag}: 2+ '*' inside math span (cmark-gfm can corrupt; use \\ast): {span.body[:80]!r}"
        )
    if not span.is_display and count_emphasis_eligible_underscores(span.body) >= 2:
        errs.append(
            f"{tag}: 2+ emphasis-eligible '_' in inline math (cmark-gfm turns '_..._' into <em>; use \\sb{{...}} or $$ block): ${span.body[:80]}$"
        )
    # Unescaped '%' inside math acts as a TeX comment!
    for k, ch in enumerate(span.body):
        if ch == "%" and not _is_escaped(span.body, k):
            errs.append(f"{tag}: unescaped '%' inside math (TeX comment): {span.body[:80]!r}")
            break
    return errs


def analyze_markdown_file(path: Path) -> tuple[list[MathSpan], list[str]]:
    """Run all offline GFM + LaTeX static checks on a Markdown file."""
    rel = str(path.relative_to(PROJECT_ROOT))
    raw_text = path.read_text(encoding="utf-8")
    masked_lines = strip_markdown_code(raw_text)
    raw_lines = raw_text.splitlines()

    errors: list[str] = []
    spans: list[MathSpan] = []

    i = 0
    n = len(masked_lines)
    while i < n:
        line_no, line = masked_lines[i]
        stripped = line.strip()

        if stripped == "$$":
            if i > 0 and raw_lines[i - 1].strip() != "":
                errors.append(
                    f"{rel}:{line_no}: opening '$$' must be preceded by a blank line"
                )
            start_line = line_no
            i += 1
            block_lines: list[str] = []
            closed = False
            while i < n:
                cur_no, cur_line = masked_lines[i]
                if cur_line.strip() == "$$":
                    if i + 1 < n and raw_lines[i + 1].strip() != "":
                        errors.append(
                            f"{rel}:{cur_no}: closing '$$' must be followed by a blank line"
                        )
                    closed = True
                    i += 1
                    break
                if "$$" in cur_line:
                    errors.append(f"{rel}:{cur_no}: stray '$$' inside display math block")
                block_lines.append(cur_line)
                i += 1
            if not closed:
                errors.append(f"{rel}:{start_line}: unclosed display math '$$' block")
            else:
                body = "\n".join(block_lines).strip()
                spans.append(MathSpan(source_file=rel, line=start_line, is_display=True, body=body))
            continue

        if "$$" in line:
            errors.append(
                f"{rel}:{line_no}: non-standalone '$$' on line (must be standalone '$$\\n...\\n$$')"
            )

        non_math_parts: list[str] = []
        line_spans: list[MathSpan] = []
        _scan_inline_math_in_line(line, line_no, rel, errors, line_spans, non_math_parts)
        spans.extend(line_spans)

        # In Markdown tables (or any piped table row), forbid `|` inside math spans.
        if stripped.startswith("|") or (
            "|" in line
            and i + 1 < n
            and re.match(r"^\s*\|?[\s:-]+\|", masked_lines[i + 1][1])
        ):
            for sp in line_spans:
                if "|" in sp.body:
                    errors.append(
                        f"{rel}:{line_no}: pipe '|' inside table math (use \\lvert/\\rvert/\\mid): ${sp.body}$"
                    )
        elif "|" in line and any("|" in sp.body for sp in line_spans):
            for sp in line_spans:
                if "|" in sp.body:
                    errors.append(
                        f"{rel}:{line_no}: pipe '|' inside math on piped line: ${sp.body}$"
                    )

        # Check cross-span emphasis-eligible '_' on the same line (or same table cell).
        if stripped.startswith("|"):
            # Check per table cell (pipe-separated)
            for cell in line.split("|"):
                cell_spans: list[MathSpan] = []
                _scan_inline_math_in_line(cell, line_no, rel, [], cell_spans, [])
                if sum(count_emphasis_eligible_underscores(sp.body) for sp in cell_spans) >= 2:
                    errors.append(
                        f"{rel}:{line_no}: 2+ emphasis-eligible '_' across math spans in one table cell (use \\sb{{...}})"
                    )
        else:
            if sum(count_emphasis_eligible_underscores(sp.body) for sp in line_spans) >= 2:
                errors.append(
                    f"{rel}:{line_no}: 2+ emphasis-eligible '_' across inline math spans on one line (use \\sb{{...}})"
                )

        non_math_text = " ".join(non_math_parts)
        m_raw = RAW_LATEX_RE.search(non_math_text)
        if m_raw:
            errors.append(
                f"{rel}:{line_no}: unrendered raw LaTeX {m_raw.group(0)!r} outside math delimiters"
            )

        i += 1

    for sp in spans:
        errors.extend(validate_math_body(sp, check_cmark_escapes=True))

    return spans, errors


def compile_math_spans_with_pdflatex(spans: list[MathSpan]) -> list[str]:
    """Compile every math span with pdflatex (amsmath, amssymb) and return error messages."""
    if not spans:
        return []
    pdflatex = shutil.which("pdflatex")
    if not pdflatex:
        return []

    def _compile_chunk(chunk: list[MathSpan]) -> tuple[int, str]:
        tex_lines = [
            r"\documentclass{article}",
            r"\usepackage[utf8]{inputenc}",
            r"\usepackage{amsmath,amssymb}",
            r"\begin{document}",
        ]
        for idx, sp in enumerate(chunk):
            tex_lines.append(rf"\typeout{{===EXPR_{idx}===}}")
            if sp.is_display:
                tex_lines.append(r"\begin{gather*}")
                tex_lines.append(sp.body)
                tex_lines.append(r"\end{gather*}")
            else:
                tex_lines.append(f"${sp.body}$")
                tex_lines.append("")
        tex_lines.append(r"\end{document}")
        tex_src = "\n".join(tex_lines) + "\n"
        with tempfile.TemporaryDirectory() as td:
            tex_file = Path(td) / "math_check.tex"
            tex_file.write_text(tex_src, encoding="utf-8")
            proc = subprocess.run(
                [pdflatex, "-interaction=nonstopmode", "-halt-on-error", tex_file.name],
                cwd=td,
                capture_output=True,
                text=True,
                check=False,
            )
            return proc.returncode, proc.stdout + "\n" + proc.stderr

    rc, log = _compile_chunk(spans)
    if rc == 0:
        return []

    errors: list[str] = []
    for sp in spans:
        sub_rc, sub_log = _compile_chunk([sp])
        if sub_rc != 0:
            err_lines = [ln for ln in sub_log.splitlines() if ln.startswith("!")]
            detail = err_lines[0] if err_lines else "pdflatex failed"
            errors.append(
                f"{sp.source_file}:{sp.line}: pdflatex error ({detail}) in {sp.body[:80]!r}"
            )
    return errors or [f"pdflatex batch failed:\n{log[-800:]}"]


class TestMarkdownGFMMath(unittest.TestCase):
    """Offline GFM + LaTeX safety suite across all documentation and benchmarks."""

    def test_doc_markdown_gfm_static_rules(self) -> None:
        all_spans: list[MathSpan] = []
        all_errors: list[str] = []
        for rel in DOC_FILES:
            path = PROJECT_ROOT / rel
            self.assertTrue(path.is_file(), f"Missing doc file: {rel}")
            spans, errs = analyze_markdown_file(path)
            all_spans.extend(spans)
            all_errors.extend(errs)
        self.assertEqual(
            all_errors,
            [],
            msg="GFM/LaTeX static errors:\n" + "\n".join(all_errors),
        )
        self.assertGreater(len(all_spans), 100, "Expected math expressions in documentation")

    def test_doc_math_compiles_with_pdflatex(self) -> None:
        if not shutil.which("pdflatex"):
            self.skipTest("pdflatex not installed")
        all_spans: list[MathSpan] = []
        for rel in DOC_FILES:
            spans, _ = analyze_markdown_file(PROJECT_ROOT / rel)
            all_spans.extend(spans)
        tex_errors = compile_math_spans_with_pdflatex(all_spans)
        self.assertEqual(
            tex_errors,
            [],
            msg="pdflatex compilation errors:\n" + "\n".join(tex_errors),
        )

    def test_benchmarks_contain_no_stray_latex(self) -> None:
        bench_root = PROJECT_ROOT / "benchmarks"
        if not bench_root.is_dir():
            self.skipTest("benchmarks directory not present")
        findings: list[str] = []
        for md_path in sorted(bench_root.rglob("*.md")):
            raw = md_path.read_text(encoding="utf-8")
            for line_no, line in strip_markdown_code(raw):
                if "$$" in line:
                    findings.append(f"{md_path.relative_to(PROJECT_ROOT)}:{line_no}: stray '$$'")
                m = RAW_LATEX_RE.search(line)
                if m:
                    findings.append(
                        f"{md_path.relative_to(PROJECT_ROOT)}:{line_no}: raw LaTeX {m.group(0)!r}"
                    )
        self.assertEqual(findings, [], msg="Benchmark LaTeX findings:\n" + "\n".join(findings))


if __name__ == "__main__":
    unittest.main()
