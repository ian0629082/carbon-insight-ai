"""Page text and printed page labels from the knowledge-base PDFs.

Citations must show the page number a reader sees, which is often not the PDF page
index: the inventory guideline prints "2-7" or "VI" in its header, and its PDF has no
page-label metadata. So for each page we use, in order:
1. a fixed offset from the PDF page index, when the source declares one
   (`page_label_offset` in sources.json: the GHG Protocol prints page 6 on PDF page 8,
   while its PDF labels just repeat the page index);
2. the PDF's own page label, when it says more than the page index;
3. a label-shaped line near the top or bottom of the page;
4. the 1-based PDF page index.
A printed label found in the text is removed from it.

Running headers and footers (a line repeated at the top or bottom of many pages, such
as the document title or a part title) are removed from the text; a running header is
kept on the page as `header`, since a part title tells which section the page is in.
Table-of-contents leader lines ("緒論 ....... I") are dropped: they match many queries
without answering any.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# "2-7", "附錄 -4", "目錄 -1", Roman numerals, or a bare page number.
LABEL_RE = re.compile(r"^(?:(?:目錄|附錄)\s*-\s*\d{1,3}|\d{1,2}\s*-\s*\d{1,3}|[IVXLC]{1,6}|\d{1,3})$")
LEADER_RE = re.compile(r"(?:\.\s*){6,}|…{3,}")
# Lines this short that repeat on many pages are page furniture, not content.
FURNITURE_MAX_CHARS = 40
FURNITURE_MIN_PAGES = 3
# Only the first/last lines of a page are checked for labels and furniture.
EDGE_LINES = 3

# pdfium marks a hyphenated line break with U+FFFE ("limita￾tions").
_CONTROL = str.maketrans({"￾": "", "­": "", "​": ""})


@dataclass
class PageText:
    pdf_page: int  # 1-based position in the file
    label: str  # printed page number, for citations
    lines: list[str]
    header: str | None = None  # running header removed from the text, e.g. a part title
    label_source: str = field(default="index")  # "offset", "pdf", "text" or "index"

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def clean_line(line: str) -> str:
    return re.sub(r"[ \t　]+", " ", line.translate(_CONTROL)).strip()


def _raw_pages(path: Path) -> list[tuple[str | None, list[str]]]:
    import pypdfium2 as pdfium  # lazy: heavy native library

    doc = pdfium.PdfDocument(str(path))
    try:
        pages = []
        for index in range(len(doc)):
            page = doc[index]
            textpage = page.get_textpage()
            text = textpage.get_text_range()
            textpage.close()
            page.close()
            try:
                label = doc.get_page_label(index) or None
            except (AttributeError, KeyError):  # older pypdfium2 or no label dictionary
                label = None
            lines = [cleaned for raw in text.splitlines() if (cleaned := clean_line(raw))]
            pages.append((label, lines))
        return pages
    finally:
        doc.close()


def _edge_indices(lines: list[str]) -> list[int]:
    """Indices of the first and last few lines, where page numbers are printed."""
    first = list(range(min(EDGE_LINES, len(lines))))
    return first + [i for i in range(max(len(lines) - EDGE_LINES, 0), len(lines)) if i not in first]


def _find_label(lines: list[str]) -> int | None:
    """Index of a label-shaped line near the top or bottom of the page, or None."""
    return next((i for i in _edge_indices(lines) if LABEL_RE.match(lines[i])), None)


def _edge_counts(pages: list[list[str]]) -> tuple[Counter[str], Counter[str]]:
    top: Counter[str] = Counter()
    bottom: Counter[str] = Counter()
    for lines in pages:
        top.update({line for line in lines[:2] if len(line) <= FURNITURE_MAX_CHARS})
        bottom.update({line for line in lines[-2:] if len(line) <= FURNITURE_MAX_CHARS})
    return top, bottom


def build_pages(raw: list[tuple[str | None, list[str]]], label_offset: int | None = None) -> list[PageText]:
    """Turns (pdf_label, lines) per page into PageText; separated from PDF reading for tests."""
    pages: list[PageText] = []
    for number, (pdf_label, lines) in enumerate(raw, start=1):
        lines = list(lines)
        if label_offset is not None and number + label_offset >= 1:
            label, source = str(number + label_offset), "offset"
            if (match := next((i for i in _edge_indices(lines) if lines[i] == label), None)) is not None:
                lines.pop(match)
        elif pdf_label and pdf_label != str(number):
            label, source = pdf_label, "pdf"
        elif (i := _find_label(lines)) is not None:
            label, source = re.sub(r"\s+", "", lines.pop(i)), "text"
        else:
            label, source = str(number), "index"
        pages.append(PageText(pdf_page=number, label=label, lines=lines, label_source=source))

    top, bottom = _edge_counts([p.lines for p in pages])
    for page in pages:
        lines = page.lines
        while lines and top[lines[0]] >= FURNITURE_MIN_PAGES:
            page.header = page.header or lines[0]
            lines.pop(0)
        while lines and bottom[lines[-1]] >= FURNITURE_MIN_PAGES:
            lines.pop()
        page.lines = [line for line in lines if not LEADER_RE.search(line)]
    return pages


def extract_pages(path: Path, label_offset: int | None = None) -> list[PageText]:
    return build_pages(_raw_pages(path), label_offset)
