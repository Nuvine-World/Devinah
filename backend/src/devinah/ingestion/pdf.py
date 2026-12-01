"""Parse a research PDF into structure-preserving records.

Conventions: page numbers are 1-based physical PDF pages. Every chunk, caption, and
section heading carries the page it starts on, so evidence can be opened in the viewer.
"""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from devinah.ingestion.names import first_author, parse_filename
from devinah.nlp.text import STOP_WORDS, clean_join, split_sentences, stem

PARSER_VERSION = 4

_ACCENT = re.compile(r" ?([̀-ͯ]) ?([A-Za-zı])")

_NUMBERED = re.compile(
    r"^(?:(?P<num>\d{1,2}(?:\.\d{1,2}){0,3})\.?|(?P<roman>[IVX]{1,5})\.|(?P<letter>[A-H])\.)"
    r"\s+(?P<title>[A-Z][^\n]{1,90})$"
)
_NAMED = re.compile(
    r"^(?:abstract|introduction|related work|related works|background|preliminar(?:y|ies)|"
    r"method(?:s|ology)?|approach|proposed method|overview|experiments?|experimental "
    r"(?:setup|settings|results|evaluation)|implementation(?: details)?|results|evaluation|"
    r"discussion|conclusions?|limitations|future work|acknowledg(?:e)?ments?|references|"
    r"bibliography|appendix|supplementary material)"
    r"(?:\s+(?:and|&)\s+[a-z]+(?:\s+[a-z]+)?)?\s*:?$",
    re.IGNORECASE,
)
_REFERENCES = re.compile(r"^(?:\d+\.?\s+|[IVX]+\.\s+)?(?:references|bibliography)$", re.I)
_APPENDIX = re.compile(r"^(?:[A-Z]\.?\s+|\d+\.?\s+)?(?:appendix|supplementary)", re.I)
_CAPTION = re.compile(r"^(?P<kind>fig(?:ure)?|table)\.?\s*(?P<num>\d+|[IVX]+)\s*[.:|]", re.I)
_KEYWORDS = re.compile(r"^(?:index terms|keywords|key words)\s*[—:\-–.]*\s*(?P<rest>.+)", re.I)
_ABSTRACT = re.compile(r"^a\s?b\s?s\s?t\s?r\s?a\s?c\s?t\b\s*[.—:\-–]*\s*(?P<rest>.*)", re.I)
_AFFILIATION = re.compile(
    r"@|universit|institut|department|school|laborator|\blab\b|college|academy|inc\.|"
    r"corporation|\bcorp\b|research center|e-?mail",
    re.I,
)
_PHRASE_BLOCKERS = {
    "which",
    "to",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "that",
    "this",
    "these",
    "we",
    "our",
    "can",
    "could",
    "has",
    "have",
    "of",
    "the",
    "and",
    "in",
    "for",
    "with",
    "by",
}


@dataclass
class Line:
    page: int
    block: int
    text: str
    size: float
    bold: bool
    italic: bool
    y: float


def _read_lines(document: pymupdf.Document) -> list[Line]:
    lines = []
    for number, page in enumerate(document, 1):
        height = page.rect.height or 1
        for block_number, block in enumerate(page.get_text("dict")["blocks"]):
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                # Rotated text is usually an arXiv stamp or margin label, not content.
                if abs(line["dir"][0] - 1) > 0.01:
                    continue
                spans = [span for span in line["spans"] if span["text"].strip()]
                if not spans:
                    continue
                # NFKC turns ligatures such as "ﬁ" into "fi" so words stay searchable.
                text = unicodedata.normalize(
                    "NFKC", "".join(span["text"] for span in line["spans"])
                )
                # LaTeX accents arrive before the letter ("na¨ıve"); attach them to it.
                text = _ACCENT.sub(lambda m: m.group(2).replace("ı", "i") + m.group(1), text)
                text = unicodedata.normalize("NFC", text).strip()
                weights = [len(span["text"].strip()) for span in spans]
                size = sum(s["size"] * w for s, w in zip(spans, weights, strict=True)) / sum(
                    weights
                )
                bold = all(span["flags"] & 16 or "bold" in span["font"].lower() for span in spans)
                italic = all(
                    span["flags"] & 2 or re.search(r"italic|oblique", span["font"], re.I)
                    for span in spans
                )
                y = line["bbox"][1] / height
                previous = lines[-1] if lines else None
                # PyMuPDF can split one visual line ("1" + "Introduction") into two.
                if (
                    previous
                    and previous.page == number
                    and previous.block == block_number
                    and abs(previous.y - y) < 0.004
                ):
                    previous.text = f"{previous.text} {text}"
                    previous.size = round(max(previous.size, size), 1)
                    previous.bold = previous.bold and bold
                    previous.italic = previous.italic and bool(italic)
                    continue
                lines.append(
                    Line(number, block_number, text, round(size, 1), bold, bool(italic), y)
                )
    return lines


def _drop_running_heads(lines: list[Line], pages: int) -> list[Line]:
    """Remove page numbers and headers/footers that repeat on many pages."""

    def key(line: Line) -> str:
        return re.sub(r"\d+", "#", line.text.casefold())

    margins = [line for line in lines if line.y < 0.08 or line.y > 0.92]
    counts = Counter()
    for page_key in {(line.page, key(line)) for line in margins}:
        counts[page_key[1]] += 1
    threshold = max(3, int(pages * 0.3))
    repeated = {text for text, count in counts.items() if count >= threshold}
    return [
        line
        for line in lines
        if not (
            (line.y < 0.08 or line.y > 0.92)
            and (key(line) in repeated or re.fullmatch(r"\d{1,4}", line.text))
        )
    ]


def _body_size(lines: list[Line]) -> float:
    counts = Counter()
    for line in lines:
        counts[round(line.size * 2) / 2] += len(line.text)
    return counts.most_common(1)[0][0] if counts else 10.0


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


_MINOR_WORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "by",
    "for",
    "in",
    "of",
    "on",
    "or",
    "the",
    "to",
    "via",
    "with",
}


def _small_caps_title(text: str) -> str:
    """'II. RELATED WORK (CAVS)' -> 'II. Related Work (CAVS)'."""
    words = text.split()
    result = []
    for index, word in enumerate(words):
        bare = word.strip("().,:;")
        if (index == 0 and re.fullmatch(r"[IVX]+\.|[A-Z]\.|\d[\d.]*", word)) or word.startswith(
            "("
        ):
            result.append(word)
        elif index > 0 and bare.casefold() in _MINOR_WORDS:
            result.append(word.casefold())
        else:
            result.append("-".join(part.capitalize() for part in word.split("-")))
    return " ".join(result)


def _heading(line: Line, body: float, toc: dict[tuple[int, str], int]) -> tuple[str, int] | None:
    text = " ".join(line.text.split())
    words = text.split()
    if not words or len(text) > 90 or len(words) > 12:
        return None
    toc_level = toc.get((line.page, _normalize(text)))
    if toc_level:
        return text, toc_level
    letters = [char for char in text if char.isalpha()]
    # IEEE-style headings are small caps: upper case and often smaller than body text.
    small_caps = len(letters) >= 4 and all(char.isupper() for char in letters)
    emphasized = line.bold or line.italic or small_caps or line.size >= body + 0.8
    if line.size < body - (2.2 if small_caps else 0.6):
        return None
    display = _small_caps_title(text) if small_caps else text
    match = _NUMBERED.match(text)
    if match and emphasized and not text.endswith((".", ",", ";")):
        if match["num"]:
            if int(match["num"].split(".")[0]) > 15:
                return None
            return display, match["num"].count(".") + 1
        if match["roman"]:
            return display, 1
        # Lettered sub-headings ("A. Calibration") need more than italics alone.
        if line.italic and not (line.bold or small_caps) and len(text.split()) > 8:
            return None
        return display, 2
    if _NAMED.match(text) and emphasized:
        return display, 1
    return None


def _words(text: str) -> set[str]:
    return {stem(word) for word in re.split(r"[^a-z0-9]+", text.casefold()) if len(word) > 2}


def _trim_banner_lines(group: list[int], lines: list[Line], filename_title: str) -> list[int]:
    """Drop whole leading lines (journal banners sit above the title) that share no word
    with the filename title. Filenames are often abbreviated, so the end of a title is
    never trimmed and text is never cut mid-line."""
    wanted = _words(filename_title) - {stem(word) for word in STOP_WORDS}
    if len(wanted) < 3:
        return group
    kept = list(group)
    while len(kept) > 1 and not (_words(lines[kept[0]].text) & wanted):
        kept.pop(0)
    return kept


def _title(lines: list[Line], metadata: dict, fallback: str) -> tuple[str, str, int]:
    """Title from the largest text on page 1; returns (title, source, last title line index)."""
    first_page = [i for i, line in enumerate(lines) if line.page == 1 and line.y < 0.55]
    sizes = sorted({lines[i].size for i in first_page if len(lines[i].text) > 3}, reverse=True)
    for size in sizes[:4]:
        group: list[int] = []
        for i in first_page:
            # Title lines share size and weight; a byline is often a hair smaller and regular.
            if abs(lines[i].size - size) < 0.6 and (
                not group or lines[i].bold == lines[group[0]].bold
            ):
                if group and i - group[-1] > 2:
                    break
                group.append(i)
        group = _trim_banner_lines(group[:4], lines, fallback)
        text = clean_join([lines[i].text for i in group])
        letters = sum(char.isalpha() for char in text)
        wanted = _words(fallback) - {stem(word) for word in STOP_WORDS}
        if len(wanted) >= 3 and not (_words(text) & wanted):
            continue  # A journal banner or byline, not the title the filename names.
        if 3 <= len(text.split()) <= 40 and letters / max(len(text), 1) > 0.6:
            return text, "pdf", group[-1]
    pdf_title = (metadata.get("title") or "").strip()
    if len(pdf_title.split()) >= 3 and not re.match(
        r"(?i)microsoft|untitled|\S+\.(?:docx?|pdf)", pdf_title
    ):
        return pdf_title, "metadata", -1
    return fallback, "filename", -1


def _keyphrases(text: str, limit: int = 10) -> list[str]:
    import yake

    extractor = yake.KeywordExtractor(lan="en", n=3, dedup_lim=0.7, top=60)
    phrases: list[str] = []
    seen: list[str] = []
    for phrase, _score in extractor.extract_keywords(text):
        words = phrase.split()
        lowered = [word.casefold() for word in words]
        # "clouds Object": a lower-case word followed by a capitalized one crosses a
        # sentence or caption boundary in the extracted text.
        crosses_boundary = any(
            a.islower() and b[:1].isupper() and b[1:].islower()
            for a, b in zip(words, words[1:], strict=False)
        )
        generic_word = (len(words) == 1 and phrase.islower()) or bool(_NAMED.match(phrase))
        if (
            len(phrase) < 3
            or crosses_boundary
            or generic_word
            or any(word in _PHRASE_BLOCKERS for word in lowered)
            or all(word in STOP_WORDS for word in lowered)
            or re.search(r"\d{3,}|https?|www|et al|\bfig\b|\btab\b", phrase, re.I)
            or not re.search(r"[A-Za-z]{2}", phrase)
        ):
            continue
        normalized = " ".join(stem(word) for word in lowered)
        if any(normalized in other or other in normalized for other in seen):
            continue
        seen.append(normalized)
        phrases.append(phrase if any(c.isupper() for c in phrase[1:]) else phrase.casefold())
        if len(phrases) == limit:
            break
    return phrases


def _chunks(paragraphs: list[tuple[int, str, str]], target: int = 140, limit: int = 220):
    chunks: list[dict] = []
    buffer: list[str] = []
    key: tuple[int, str] | None = None

    def flush():
        if buffer and key:
            text = " ".join(buffer)
            if len(text.split()) >= 6:
                chunks.append({"page": key[0], "section": key[1], "text": text})
        buffer.clear()

    for page, section, text in paragraphs:
        size = len(text.split())
        if (page, section) != key or sum(len(b.split()) for b in buffer) + size > limit:
            flush()
            key = (page, section)
        if size > limit:
            piece: list[str] = []
            for sentence in split_sentences(text):
                piece.append(sentence)
                if sum(len(p.split()) for p in piece) >= target:
                    buffer.extend(piece)
                    flush()
                    piece = []
            buffer.extend(piece)
        else:
            buffer.append(text)
        if sum(len(b.split()) for b in buffer) >= target:
            flush()
    flush()
    return chunks


def _split_references(lines: list[str], blocks: list[str]) -> list[str]:
    for pattern in (r"^\s*\[\d{1,3}\]", r"^\s*\d{1,3}\.(?:\s+\S|$)"):
        starts = [i for i, line in enumerate(lines) if re.match(pattern, line)]
        if len(starts) >= 3:
            entries = [
                clean_join(lines[start:end])
                for start, end in zip(starts, starts[1:] + [len(lines)], strict=True)
            ]
            break
    else:
        entries = blocks
    return [entry[:600] for entry in entries if len(entry) > 20][:400]


def parse_pdf(path: Path) -> dict:
    author_part, filename_year, filename_title, underscored = parse_filename(path.stem)
    with pymupdf.open(path) as document:
        metadata = {k: v for k, v in (document.metadata or {}).items() if v and k != "encryption"}
        toc_entries = document.get_toc(simple=True)
        page_count = document.page_count
        lines = _read_lines(document)
    lines = _drop_running_heads(lines, page_count)
    body = _body_size(lines)
    toc = {(page, _normalize(title)): level for level, title, page in toc_entries if page > 0}
    title, title_source, title_end = _title(lines, metadata, filename_title)

    byline_lines = []
    for line in lines[title_end + 1 : title_end + 16]:
        if line.page != 1 or _ABSTRACT.match(line.text) or _NUMBERED.match(line.text):
            break
        if not _AFFILIATION.search(line.text):
            byline_lines.append(line.text)
    byline = " ".join(byline_lines)[:400]
    author = first_author(author_part, byline, underscored)
    year = filename_year
    if year is None:
        created = re.search(r"(?:19|20)\d{2}", metadata.get("creationDate", ""))
        year = int(created.group()) if created else None

    sections: list[dict] = []
    captions: list[dict] = []
    paragraphs: list[tuple[int, str, str]] = []
    reference_lines: list[str] = []
    reference_blocks: list[str] = []
    author_keywords: list[str] = []
    abstract: dict | None = None
    section = "Front matter"
    in_references = False
    collecting_abstract = False

    blocks: dict[tuple[int, int], list[Line]] = {}
    for line in lines[title_end + 1 :]:
        blocks.setdefault((line.page, line.block), []).append(line)

    for (page, _), block_lines in blocks.items():
        heading = _heading(block_lines[0], body, toc)
        rest = block_lines
        if heading and not _ABSTRACT.match(heading[0]):
            title_text, level = heading
            sections.append({"title": title_text, "level": level, "page": page})
            section = title_text
            if _REFERENCES.match(title_text):
                in_references = True
            elif in_references and _APPENDIX.match(title_text):
                in_references = False
            collecting_abstract = False
            rest = block_lines[1:]
        if in_references:
            reference_lines.extend(line.text for line in rest)
            if rest:
                reference_blocks.append(clean_join([line.text for line in rest]))
            continue
        text = clean_join([line.text for line in rest])
        if not text:
            continue
        if page <= 2 and abstract is None and (match := _ABSTRACT.match(text)):
            abstract = {"page": page, "text": match["rest"]}
            sections.append({"title": "Abstract", "level": 1, "page": page})
            section = "Abstract"
            collecting_abstract = True
            text = match["rest"]
        elif page <= 2 and (match := _KEYWORDS.match(text)):
            author_keywords = [
                item.strip(" .")
                for item in re.split(r"[,;·•]|\s—\s", match["rest"])
                if 1 < len(item.strip(" .")) < 60 and not _NAMED.match(item.strip(" ."))
            ][:12]
            collecting_abstract = False
            continue
        elif collecting_abstract and abstract is not None and len(abstract["text"].split()) < 350:
            abstract["text"] = f"{abstract['text']} {text}".strip()
        for index, line in enumerate(rest):
            if caption := _CAPTION.match(line.text):
                kind = "table" if caption["kind"].lower().startswith("t") else "figure"
                caption_text = clean_join([item.text for item in rest[index:]])
                captions.append(
                    {
                        "kind": kind,
                        "label": caption["num"],
                        "page": page,
                        "text": caption_text[:500],
                    }
                )
                break
        if text:
            paragraphs.append((page, section, text))

    if abstract is None:
        for page, _section, text in paragraphs:
            if page == 1 and len(text.split()) >= 80:
                abstract = {"page": page, "text": text}
                break
    if abstract:
        abstract["text"] = " ".join(abstract["text"].split())[:3000]

    chunks = _chunks(paragraphs)
    body_text = " ".join(chunk["text"] for chunk in chunks)
    keyphrase_source = ". ".join(
        [title, abstract["text"] if abstract else "", ", ".join(author_keywords)]
        + [" ".join(body_text.split()[:1500])]
    )
    return {
        "parser_version": PARSER_VERSION,
        "filename": path.name,
        "title": title,
        "title_source": title_source,
        "first_author": author[0] if author else None,
        "author_sort": author[1] if author else None,
        "byline": byline,
        "year": year,
        "page_count": page_count,
        "metadata": metadata,
        "abstract": abstract,
        "author_keywords": author_keywords,
        "keyphrases": _keyphrases(keyphrase_source),
        "sections": sections,
        "captions": captions,
        "chunks": chunks,
        "references": _split_references(reference_lines, reference_blocks),
        "word_count": len(body_text.split()),
    }


def extract_tables(path: Path, pages: list[int], limit_rows: int = 25) -> list[dict]:
    """Structured tables for the given 1-based pages (slow, so run on demand)."""
    tables = []
    with pymupdf.open(path) as document:
        for number in pages[:40]:
            if not 1 <= number <= document.page_count:
                continue
            page = document[number - 1]
            try:
                found = page.find_tables()
            except Exception:  # noqa: BLE001 - table detection is best effort per page
                continue
            for table in found.tables:
                rows = [
                    [" ".join((cell or "").split()) for cell in row][:14]
                    for row in table.extract()[:limit_rows]
                ]
                filled = sum(1 for row in rows for cell in row if cell)
                if len(rows) >= 2 and filled >= 4:
                    tables.append({"page": number, "rows": rows})
    return tables
