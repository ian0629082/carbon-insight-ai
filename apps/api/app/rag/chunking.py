"""Splits page text into passages ("chunks") for retrieval and citation.

Strategy (recorded as CHUNKING_VERSION on every ingested document):
1. Section boundaries first. A heading line (第貳篇／一、／附錄一 in Chinese, CHAPTER n /
   Appendix X in English) closes the current chunk, so a chunk does not mix two topics;
   the heading path is kept as `section_title`. Bullet topics (⚫) are not boundaries:
   most hold a sentence or two, and cutting there left passages too short to answer
   anything. A section too short to stand alone (a heading and a line) is carried into
   the next chunk instead of becoming one.
2. Then size. A section longer than `max_chars` is cut at line boundaries, and the next
   chunk repeats the last `overlap_chars` of the previous one so a sentence near the cut
   is retrievable from both sides.
3. A tail shorter than `min_chars` is merged into the previous chunk of the same section.

Chunks may span pages; the page range is kept for citations. Lines are joined with
newlines so tables stay readable; citation checks compare text with whitespace removed.

Sizes are in characters. Chinese packs roughly one token per character and English
about four characters per token, so the English limits are larger for a similar token
count per chunk.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .pdf_text import PageText

CHUNKING_VERSION = "v1-heading-size"


@dataclass(frozen=True)
class ChunkingConfig:
    max_chars: int
    overlap_chars: int
    min_chars: int


CONFIGS = {
    "zh": ChunkingConfig(max_chars=700, overlap_chars=100, min_chars=120),
    "en": ChunkingConfig(max_chars=1800, overlap_chars=250, min_chars=300),
}

# (level, pattern, max length). Level 1 = part/chapter/appendix, 2 = numbered section.
# Headings are short; a long line starting with "一、" is a list item in running text.
_HEADINGS: list[tuple[int, re.Pattern[str], int]] = [
    (1, re.compile(r"^第[壹貳參肆伍陸柒捌玖拾]+篇[、\s]"), 40),
    (1, re.compile(r"^(?:緒\s*論|參考文獻)$"), 10),
    (1, re.compile(r"^附錄[一二三四五六七八九十]+、"), 60),
    (1, re.compile(r"^附表[一二三四五六七八九十]+[、，]"), 60),
    (1, re.compile(r"^CHAPTER \d+:? [A-Z]"), 80),
    # Title case after the letter, so "Appendix B). It is not…" in running text is not a heading.
    (1, re.compile(r"^Appendix [A-Z] [A-Z][A-Za-z ,'-]+$"), 80),
    (2, re.compile(r"^[一二三四五六七八九十]+、\S{2}"), 30),
]
# A running chapter header ends with its page number: "CHAPTER 3 Setting Organizational Boundaries 23".
_TRAILING_PAGE = re.compile(r"\s+\d{1,3}$")


def heading_level(line: str) -> int | None:
    for level, pattern, max_len in _HEADINGS:
        if len(line) <= max_len and pattern.match(line):
            return level
    return None


_CJK = r"[㐀-鿿＀-￯]"


def _normalize_heading(line: str) -> str:
    """One spelling per heading: the body says "第貳篇、事業…" and the running header
    "第貳篇 事業…"; "緒 論" is "緒論"; "CHAPTER 1:" is "CHAPTER 1"."""
    title = _TRAILING_PAGE.sub("", line).strip()
    title = re.sub(rf"(?<={_CJK})\s+(?={_CJK})", "", title)
    title = re.sub(r"^(第[壹貳參肆伍陸柒捌玖拾]+篇)[、\s]*", r"\1 ", title)
    return re.sub(r"^(CHAPTER \d+):", r"\1", title)


@dataclass(frozen=True)
class Chunk:
    index: int
    text: str
    section_title: str | None
    pdf_page_start: int
    pdf_page_end: int
    page_label_start: str
    page_label_end: str

    def embedding_text(self, document_title: str) -> str:
        """What is embedded: the passage with its document and section, which helps
        retrieval when the passage itself never names its topic."""
        parts = [document_title, self.section_title or "", self.text]
        return "\n".join(part for part in parts if part)


@dataclass
class _Line:
    text: str
    pdf_page: int
    label: str


class _Builder:
    def __init__(self, config: ChunkingConfig):
        self.config = config
        self.chunks: list[Chunk] = []
        self.buffer: list[_Line] = []
        self.new_lines = 0  # lines in the buffer that are not overlap from the previous chunk
        self.titles: dict[int, str] = {}

    @property
    def section(self) -> str | None:
        return " > ".join(self.titles[level] for level in sorted(self.titles)) or None

    def enter_section(self, level: int, title: str) -> bool:
        """Closes the current chunk and enters a new section; False if already in it."""
        if self.titles.get(level) == title:
            return False
        # Before the titles change, so the chunk is filed under the section it came from.
        self.flush(keep_overlap=False, carry_short=True)
        self.titles = {lvl: t for lvl, t in self.titles.items() if lvl < level}
        self.titles[level] = title
        return True

    def size(self) -> int:
        return sum(len(line.text) for line in self.buffer)

    def flush(self, *, keep_overlap: bool, carry_short: bool = False) -> None:
        if self.new_lines == 0:
            self.buffer = []
            return
        if carry_short and self.size() < self.config.min_chars:
            return  # too short to stand alone: the next section continues this chunk
        lines = self.buffer
        text = "\n".join(line.text for line in lines)
        previous = self.chunks[-1] if self.chunks else None
        if len(text) < self.config.min_chars and previous and previous.section_title == self.section:
            fresh = lines[len(lines) - self.new_lines :]
            merged = previous.text + "\n" + "\n".join(line.text for line in fresh)
            self.chunks[-1] = Chunk(
                previous.index,
                merged,
                previous.section_title,
                previous.pdf_page_start,
                fresh[-1].pdf_page,
                previous.page_label_start,
                fresh[-1].label,
            )
        else:
            self.chunks.append(
                Chunk(
                    len(self.chunks),
                    text,
                    self.section,
                    lines[0].pdf_page,
                    lines[-1].pdf_page,
                    lines[0].label,
                    lines[-1].label,
                )
            )
        self.buffer = self._overlap(lines) if keep_overlap else []
        self.new_lines = 0

    def _overlap(self, lines: list[_Line]) -> list[_Line]:
        kept: list[_Line] = []
        total = 0
        for line in reversed(lines):
            if total + len(line.text) > self.config.overlap_chars:
                break
            kept.insert(0, line)
            total += len(line.text)
        return kept

    def add(self, line: _Line) -> None:
        level = heading_level(line.text)
        if level is not None and not self.enter_section(level, _normalize_heading(line.text)):
            return  # the same running chapter header repeated on a new page
        self.buffer.append(line)
        self.new_lines += 1
        if self.size() >= self.config.max_chars:
            self.flush(keep_overlap=True)


def chunk_pages(pages: Iterable[PageText], language: str, config: ChunkingConfig | None = None) -> list[Chunk]:
    """`config` overrides the language's sizes (tests use small ones)."""
    config = config or CONFIGS.get(language)
    if config is None:
        raise ValueError(f"no chunking settings for language {language!r}")
    builder = _Builder(config)
    for page in pages:
        # A running header that is itself a heading (a part title) sets the section,
        # so a page that continues a part is filed under it.
        if page.header and (level := heading_level(page.header)) is not None:
            builder.enter_section(level, _normalize_heading(page.header))
        for text in page.lines:
            builder.add(_Line(text, page.pdf_page, page.label))
    builder.flush(keep_overlap=False)
    return builder.chunks
