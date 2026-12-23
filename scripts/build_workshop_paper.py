"""Build script for paper/harness2_workshop_paper.tex -> PDF and arXiv bundle."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PAPER_DIR = PROJECT_ROOT / "paper"
FIGURES_SRC_DIR = PROJECT_ROOT / "results" / "figures"
TEX_NAME = "harness2_workshop_paper.tex"
JOB_NAME = "harness2_workshop_paper"
PDF_PATH = PAPER_DIR / f"{JOB_NAME}.pdf"
LOG_PATH = PAPER_DIR / f"{JOB_NAME}.log"
BBL_PATH = PAPER_DIR / f"{JOB_NAME}.bbl"
ARXIV_TAR_PATH = PAPER_DIR / "arxiv_submission.tar.gz"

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


def _build_and_verify_arxiv_bundle(
    tex_source: str,
    bbl_source: str,
    expected_pages: int,
    max_overfull_pt: float,
) -> int:
    """Package a self-contained arXiv tarball and compile-test without BibTeX."""
    first_five = tex_source.splitlines()[:5]
    if not any(line.strip() == r"\pdfoutput=1" for line in first_five):
        print("ERROR: \\pdfoutput=1 missing in first 5 lines.", file=sys.stderr)
        return 3

    arxiv_tex = tex_source.replace(
        r"\graphicspath{{figures/}{../results/figures/}}",
        r"\graphicspath{{figures/}}",
    )
    if "../" in arxiv_tex:
        print("ERROR: Parent-directory reference '../' remains in arXiv main.tex.", file=sys.stderr)
        return 3

    referenced_figs = sorted(set(re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", arxiv_tex)))
    if not referenced_figs:
        print("ERROR: No figures detected in main.tex.", file=sys.stderr)
        return 3

    with tempfile.TemporaryDirectory(prefix="arxiv_bundle_") as tmp_str:
        stage_dir = Path(tmp_str) / "stage"
        fig_dir = stage_dir / "figures"
        fig_dir.mkdir(parents=True, exist_ok=True)

        (stage_dir / "main.tex").write_text(arxiv_tex, encoding="utf-8")
        (stage_dir / "main.bbl").write_text(bbl_source, encoding="utf-8")

        for fig_name in referenced_figs:
            src_fig = FIGURES_SRC_DIR / fig_name
            if not src_fig.is_file():
                print(f"ERROR: Missing figure {src_fig}", file=sys.stderr)
                return 3
            shutil.copy2(src_fig, fig_dir / fig_name)

        # Deterministic tar.gz creation (sorted names, normalized mtime/uid/gid)
        if ARXIV_TAR_PATH.exists():
            ARXIV_TAR_PATH.unlink()
        with tarfile.open(ARXIV_TAR_PATH, "w:gz") as tar:
            for rel_path in sorted(p.relative_to(stage_dir) for p in stage_dir.rglob("*") if p.is_file()):
                full_path = stage_dir / rel_path
                tinfo = tar.gettarinfo(str(full_path), arcname=str(rel_path))
                tinfo.uid = 0
                tinfo.gid = 0
                tinfo.uname = ""
                tinfo.gname = ""
                tinfo.mtime = 0
                with full_path.open("rb") as fh:
                    tar.addfile(tinfo, fh)

        # Simulate arXiv AutoTeX: extract tarball into a clean dir and run pdflatex ONLY (no bibtex)
        verify_dir = Path(tmp_str) / "verify"
        verify_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(ARXIV_TAR_PATH, "r:gz") as tar:
            tar.extractall(verify_dir, filter="data")

        for pass_idx in (1, 2):
            proc = _run_cmd(
                ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
                cwd=verify_dir,
            )
            if proc.returncode != 0:
                print(f"ERROR: arXiv AutoTeX simulation pass {pass_idx} failed.", file=sys.stderr)
                print(proc.stdout[-2500:], file=sys.stderr)
                return proc.returncode or 4

        verify_log = (verify_dir / "main.log").read_text(encoding="utf-8", errors="replace")
        verify_diag = _parse_log_diagnostics(verify_log)
        verify_pages = _get_page_count(verify_dir / "main.pdf")
        sev_ov = verify_diag["severe_overfull_hboxes"]
        undef = verify_diag["undefined_warnings"]

        tar_size = ARXIV_TAR_PATH.stat().st_size
        print(f"arXiv Bundle: {ARXIV_TAR_PATH} ({tar_size:,} bytes)")
        print(
            f"arXiv AutoTeX Sim (pdflatex-only, no bibtex): "
            f"Pages={verify_pages} (expected {expected_pages}) | "
            f"Overfull > {max_overfull_pt:.1f}pt: {len(sev_ov)} | "  # type: ignore[arg-type]
            f"Undefined warnings: {len(undef)}"  # type: ignore[arg-type]
        )
        if sev_ov or undef or verify_pages != expected_pages:
            print("FAIL: arXiv AutoTeX simulation failed validation.", file=sys.stderr)
            return 4

    return 0


def build_paper(*, max_overfull_pt: float = 10.0, arxiv_bundle: bool = False) -> int:
    tex_path = PAPER_DIR / TEX_NAME
    if not tex_path.is_file():
        print(f"ERROR: Missing {tex_path}", file=sys.stderr)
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

        if arxiv_bundle:
            if not BBL_PATH.is_file():
                print(f"ERROR: Missing compiled {BBL_PATH} for arXiv bundle.", file=sys.stderr)
                return 3
            tex_source = tex_path.read_text(encoding="utf-8")
            bbl_source = BBL_PATH.read_text(encoding="utf-8")
            return _build_and_verify_arxiv_bundle(
                tex_source=tex_source,
                bbl_source=bbl_source,
                expected_pages=pages,
                max_overfull_pt=max_overfull_pt,
            )

        return 0
    finally:
        _cleanup_aux(PAPER_DIR, JOB_NAME)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build workshop/arXiv paper PDF and optional arXiv tarball.")
    parser.add_argument(
        "--arxiv-bundle",
        action="store_true",
        help="Also package and AutoTeX-verify paper/arxiv_submission.tar.gz.",
    )
    parser.add_argument(
        "--max-overfull-pt",
        type=float,
        default=10.0,
        help="Maximum allowed overfull \\hbox in pt before failing.",
    )
    args = parser.parse_args()
    return build_paper(max_overfull_pt=args.max_overfull_pt, arxiv_bundle=args.arxiv_bundle)


if __name__ == "__main__":
    raise SystemExit(main())
