"""Build script for paper/harness2_workshop_paper.tex -> paper/harness2_workshop_paper.pdf."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PAPER_DIR = PROJECT_ROOT / "paper"
TEX_NAME = "harness2_workshop_paper.tex"
JOB_NAME = "harness2_workshop_paper"
PDF_PATH = PAPER_DIR / f"{JOB_NAME}.pdf"
LOG_PATH = PAPER_DIR / f"{JOB_NAME}.log"

AUX_EXTENSIONS = (
    ".aux",
    ".log",
    ".out",
    ".bbl",
    ".blg",
    ".toc",
    ".fls",
    ".fdb_latexmk",
    ".synctex.gz",
    ".spl",
)


def _run_cmd(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )


def _cleanup_aux(paper_dir: Path, job_name: str) -> None:
    for ext in AUX_EXTENSIONS:
        p = paper_dir / f"{job_name}{ext}"
        if p.exists():
            p.unlink()
    missfont = paper_dir / "missfont.log"
    if missfont.exists():
        missfont.unlink()


def _parse_log_diagnostics(log_text: str) -> dict[str, object]:
    overfull_hboxes: list[tuple[float, str]] = []
    for line in log_text.splitlines():
        m = re.search(r"Overfull \\hbox \(([0-9.]+)pt too wide\)", line)
        if m:
            pts = float(m.group(1))
            overfull_hboxes.append((pts, line.strip()))

    severe_overfull = [(pts, ln) for pts, ln in overfull_hboxes if pts > 10.0]

    undef_patterns = (
        r"LaTeX Warning: Citation .* undefined",
        r"LaTeX Warning: Reference .* undefined",
        r"LaTeX Warning: There were undefined references",
        r"LaTeX Warning: There were multiply-defined labels",
        r"Package natbib Warning: Citation .* undefined",
    )
    undef_warnings: list[str] = []
    for pat in undef_patterns:
        for m in re.finditer(pat, log_text):
            undef_warnings.append(m.group(0))

    return {
        "all_overfull_hboxes": overfull_hboxes,
        "severe_overfull_hboxes": severe_overfull,
        "undefined_warnings": undef_warnings,
    }


def _get_page_count(pdf_path: Path) -> int:
    proc = _run_cmd(["pdfinfo", str(pdf_path)], cwd=pdf_path.parent)
    if proc.returncode == 0:
        m = re.search(r"^Pages:\s+(\d+)", proc.stdout, re.MULTILINE)
        if m:
            return int(m.group(1))
    return -1


def build_paper(*, max_overfull_pt: float = 10.0) -> int:
    if not (PAPER_DIR / TEX_NAME).is_file():
        print(f"ERROR: Missing {PAPER_DIR / TEX_NAME}", file=sys.stderr)
        return 1

    steps = [
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", TEX_NAME],
        ["bibtex", JOB_NAME],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", TEX_NAME],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", TEX_NAME],
    ]

    try:
        for idx, cmd in enumerate(steps, start=1):
            proc = _run_cmd(cmd, cwd=PAPER_DIR)
            if proc.returncode != 0:
                print(f"ERROR: Step {idx} failed: {' '.join(cmd)}", file=sys.stderr)
                print(proc.stdout[-3000:], file=sys.stderr)
                print(proc.stderr[-1500:], file=sys.stderr)
                return proc.returncode or 1

        if not LOG_PATH.is_file() or not PDF_PATH.is_file():
            print("ERROR: Expected PDF or log file was not produced.", file=sys.stderr)
            return 1

        log_text = LOG_PATH.read_text(encoding="utf-8", errors="replace")
        diag = _parse_log_diagnostics(log_text)
        pages = _get_page_count(PDF_PATH)
        size_bytes = PDF_PATH.stat().st_size

        all_ov: list[tuple[float, str]] = diag["all_overfull_hboxes"]  # type: ignore[assignment]
        sev_ov: list[tuple[float, str]] = diag["severe_overfull_hboxes"]  # type: ignore[assignment]
        undef: list[str] = diag["undefined_warnings"]  # type: ignore[assignment]

        print(f"Built: {PDF_PATH}")
        print(f"Pages: {pages} | Size: {size_bytes:,} bytes")
        print(f"Overfull \\hbox total: {len(all_ov)} | > {max_overfull_pt:.1f}pt: {len(sev_ov)}")
        for pts, ln in all_ov:
            print(f"  [{pts:.2f}pt] {ln}")
        print(f"Undefined citation/reference warnings: {len(undef)}")
        for w in undef:
            print(f"  {w}")

        if sev_ov or undef:
            print("FAIL: Severe overfull hboxes or undefined references detected.", file=sys.stderr)
            return 2

        return 0
    finally:
        _cleanup_aux(PAPER_DIR, JOB_NAME)


if __name__ == "__main__":
    raise SystemExit(build_paper())
