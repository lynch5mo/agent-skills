#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf>=1.24.0"]
# ///
"""Reusable adaptive FlowLine PDF paragraph reflow & Markdown hard-wrap linter.

Designed for mixed Chinese/English research PDFs (broker notes, working papers,
translated articles) where fixed line-spacing thresholds fail:
- Chinese PDFs often have wide intra-paragraph leading (r_line ~ 1.50-1.85) that
  PyMuPDF's raw ``get_text("blocks")`` splits into per-line blocks.
- English PDFs (e.g., Credit Suisse GMN, IMF WP) have tight intra-paragraph
  leading (r_line ~ 1.15-1.27) and inter-paragraph gaps around 1.69-1.90, so a
  hardcoded threshold like 1.9 falsely merges distinct paragraphs.

This module estimates each PDF's own ``r_line`` (25th percentile of consecutive
same-font, same-margin baseline ratios) and merges only true intra-paragraph
wraps while preserving headings, lists, TOC leader lines, and indented breaks.

Usage (library):
    from pdf_flowline_reflow import estimate_doc_metrics, reflow_page, reflow_pdf

Usage (CLI):
    uv run --with pymupdf pdf_flowline_reflow.py extract input.pdf -o output.md
    uv run --with pymupdf pdf_flowline_reflow.py lint-md /path/to/_prepared_md_v2
"""
from __future__ import annotations

import argparse
import re
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# CJK ideographs & CJK/fullwidth punctuation (deliberately excludes curly quotes
# “”‘’ and dashes —… that English PDFs also use).
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

LIST_START_RE = re.compile(
    r"^(?:[•●▪▫■□◆◇▸►‣⁃\*]\s*|"
    r"[-–—]\s+|"
    r"(?:\d{1,2}|[一二三四五六七八九十]+)[.、．)]\s+|"
    r"[（(](?:\d{1,2}|[a-zA-Z]|[一二三四五六七八九十]+)[）)]\s*|"
    r"(?:Exhibit|Figure|Chart|Table|Source|Note|Footnotes?|图|表|来源|注)\s*\d*\s*[:：.])",
    re.I,
)


@dataclass(frozen=True)
class FlowLine:
    text: str
    x0: float
    x1: float
    baseline: float
    size: float
    is_bold: bool


def clean_line_text(text: str) -> str:
    text = (
        text.replace("\u00a0", " ")
        .replace("\u200b", "")
        .replace("\r", "")
        .replace("\t", " ")
    )
    text = re.sub(r" {2,}", " ", text)
    return text.strip()


def extract_page_lines(page: Any) -> list[FlowLine]:
    data = page.get_text("dict", sort=True)
    out: list[FlowLine] = []
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for ln in block.get("lines", []):
            spans = ln.get("spans", [])
            raw = "".join(str(s.get("text", "")) for s in spans)
            txt = clean_line_text(raw)
            if not txt:
                continue
            x0, _y0, x1, _y1 = ln.get("bbox") or (0, 0, 0, 0)
            sz = max(float(s.get("size", 0) or 0) for s in spans)
            bl = float(spans[0]["origin"][1])
            bold_chars = sum(
                len(str(s.get("text", "")).strip())
                for s in spans
                if (int(s.get("flags", 0)) & 16) or "Bold" in str(s.get("font", ""))
            )
            is_bold = (bold_chars / max(len(txt), 1)) >= 0.7
            out.append(FlowLine(txt, float(x0), float(x1), bl, sz, is_bold))
    return out


def estimate_doc_metrics(doc: Any, max_sample_pages: int = 15) -> tuple[float, float]:
    """Return ``(body_font_size, r_line)`` estimated from the document."""
    sizes: list[float] = []
    ratios: list[float] = []
    for pno in range(min(len(doc), max_sample_pages)):
        lines = extract_page_lines(doc[pno])
        prev: FlowLine | None = None
        for ln in lines:
            if len(ln.text) >= 15:
                sizes.append(round(ln.size, 1))
            if prev and abs(prev.size - ln.size) < 0.6 and abs(prev.x0 - ln.x0) <= 3.5:
                r = (ln.baseline - prev.baseline) / max(prev.size, ln.size, 1.0)
                if 0.85 <= r <= 3.5:
                    ratios.append(round(r, 2))
            prev = ln
    body_sz = statistics.mode(sizes) if sizes else 10.0
    ratios.sort()
    r_line = ratios[len(ratios) // 4] if ratios else 1.35
    return body_sz, r_line


def join_lines(left: str, right: str) -> str:
    a, b = left.rstrip(), right.lstrip()
    if not a or not b:
        return a + b
    if a.endswith("\u00ad"):
        return a[:-1] + b
    if CJK_CHAR_RE.match(a[-1]) or CJK_CHAR_RE.match(b[0]):
        return a + b
    return a + " " + b


def continues_paragraph(prev: FlowLine, curr: FlowLine, r_line: float) -> bool:
    size = max(prev.size, curr.size)
    if size <= 0 or abs(prev.size - curr.size) >= 0.6:
        return False
    if prev.is_bold != curr.is_bold and len(prev.text) < 45:
        return False
    if "...." in prev.text or "...." in curr.text:
        return False
    r = (curr.baseline - prev.baseline) / size
    r_max = min(r_line * 1.24, r_line + 0.32)
    if not (0.75 <= r <= r_max):
        return False
    if LIST_START_RE.match(curr.text):
        return False
    dx0 = curr.x0 - prev.x0
    if abs(dx0) <= 4.0:
        return True
    # First-line paragraph indent returning to body left margin
    if -42.0 <= dx0 <= -6.0:
        return True
    # Hanging indent continuation under a list item
    if 6.0 <= dx0 <= 32.0 and LIST_START_RE.match(prev.text):
        return True
    return False


def reflow_page(page: Any, r_line: float) -> list[str]:
    lines = extract_page_lines(page)
    paras: list[str] = []
    cur_txt: str | None = None
    prev: FlowLine | None = None
    for ln in lines:
        if cur_txt is not None and prev is not None and continues_paragraph(prev, ln, r_line):
            cur_txt = join_lines(cur_txt, ln.text)
        else:
            if cur_txt is not None:
                paras.append(cur_txt.strip())
            cur_txt = ln.text
        prev = ln
    if cur_txt is not None:
        paras.append(cur_txt.strip())
    return paras


def reflow_pdf(pdf_path: Path) -> str:
    import pymupdf as fitz

    doc = fitz.open(pdf_path)
    try:
        _, r_line = estimate_doc_metrics(doc)
        chunks: list[str] = []
        for pno in range(len(doc)):
            paras = reflow_page(doc[pno], r_line)
            block = [f"<!-- page: {pno + 1} -->"]
            block.extend(paras)
            chunks.append("\n\n".join(block))
        return "\n\n".join(chunks).strip() + "\n"
    finally:
        doc.close()


def lint_hard_wraps(target: Path) -> tuple[int, int, list[tuple[str, str]]]:
    """Scan Markdown file(s) for text paragraphs containing raw single ``\\n``."""
    files = [target] if target.is_file() else sorted(target.rglob("*.md"))
    total_blocks = 0
    bad_blocks = 0
    samples: list[tuple[str, str]] = []
    for fp in files:
        txt = fp.read_text(encoding="utf-8")
        body = txt.split("\n---\n", 1)[1] if txt.startswith("---\n") and "\n---\n" in txt else txt
        for blk in body.split("\n\n"):
            s = blk.strip()
            if not s or s.startswith(("<!--", "![", "|", "```", ">", "- ", "* ")):
                continue
            total_blocks += 1
            if "\n" in s:
                bad_blocks += 1
                if len(samples) < 10:
                    samples.append((fp.name, s[:120]))
    return total_blocks, bad_blocks, samples


def main() -> int:
    parser = argparse.ArgumentParser(description="Adaptive FlowLine PDF reflow & Markdown hard-wrap linter")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extract", help="Extract and reflow a PDF into clean Markdown")
    p_ext.add_argument("pdf", type=Path)
    p_ext.add_argument("-o", "--output", type=Path, default=None)

    p_lint = sub.add_parser("lint-md", help="Check Markdown file(s) for hard single-newline wraps inside paragraphs")
    p_lint.add_argument("target", type=Path)
    p_lint.add_argument("--max-bad", type=int, default=0)

    args = parser.parse_args()
    if args.cmd == "extract":
        md = reflow_pdf(args.pdf)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(md, encoding="utf-8")
            print(f"Wrote {args.output} ({len(md)} chars)")
        else:
            sys.stdout.write(md)
        return 0

    total, bad, samples = lint_hard_wraps(args.target)
    print(f"lint-md: total_blocks={total}, blocks_with_hard_single_nl={bad}")
    for fname, preview in samples:
        print(f"  HARD_NL: {fname} | {preview!r}")
    return 0 if bad <= args.max_bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
