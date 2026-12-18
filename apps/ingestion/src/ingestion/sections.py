"""Section-aware restructuring of PDF chapter pages before chunking.

Each chapter's opening page lists the chapter outline: ALL-CAPS major sections and
Title-Case subsections, ending with "FURTHER READING". Those exact headings are used to
split the chapter's body (all of its pages joined, so sentences that cross a page break
are rejoined) into sections. Every resulting document carries ``section_title``, e.g.
``"SYNTHESIS OF N-GLYCANS IN EUKARYOTES > Synthesis of the Dolichol-Linked Precursor"``.

Also handled:

* **Figure and table captions** (``FIGURE 9.1. ...``) are lifted out of the text flow,
  where they often interrupt a sentence, and placed according to ``captions``:
  ``"with_reference"`` puts each caption right after the first sentence that cites it
  ("... (Figure 9.1)."), ``"separate"`` makes each caption its own document, and
  ``"inline"`` leaves them where the PDF put them.
* **Back matter** (ACKNOWLEDGMENTS, FURTHER READING reference lists) is dropped when
  ``drop_back_matter`` is set: lists of citations match many queries and answer none.
* The chapter's **drop-cap** first letter ("N" + "-Glycans are ...") is restored.

Documents that are not chapter pages (front matter, glossary, study guide) are returned
unchanged, after the chapter sections.
"""

from __future__ import annotations

import re

from langchain_core.documents import Document

BACK_MATTER = {"ACKNOWLEDGMENTS", "ACKNOWLEDGMENT", "FURTHER READING", "REFERENCES"}
CAPTION_START = re.compile(r"^(FIGURE|TABLE)\s+(\d+\.\d+)\.\s")
# Caption lines are set in a smaller font, so they are longer than body lines
# (median 110 vs 82 characters in this PDF). A caption continues while lines stay long.
CAPTION_LINE_MIN = 95
CAPTION_MODES = {"inline", "with_reference", "separate"}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _is_caps_heading(line: str) -> bool:
    letters = [c for c in line if c.isalpha()]
    return len(letters) >= 3 and all(not c.islower() for c in letters)


def build_section_documents(
    documents: list[Document],
    captions: str = "with_reference",
    drop_back_matter: bool = True,
) -> list[Document]:
    if captions not in CAPTION_MODES:
        raise ValueError(f"captions must be one of {sorted(CAPTION_MODES)}, got {captions!r}")

    chapters: dict[int, list[Document]] = {}
    others: list[Document] = []
    for doc in documents:
        number = doc.metadata.get("chapter_number")
        if doc.metadata.get("section") == "chapter" and number is not None:
            chapters.setdefault(int(number), []).append(doc)
        else:
            others.append(doc)

    out: list[Document] = []
    for number in sorted(chapters):
        out.extend(_chapter_sections(chapters[number], captions, drop_back_matter))
    return out + others


# ---------------------------------------------------------------------------


def _parse_opener(lines: list[str]) -> tuple[list[str], int, str]:
    """Return (outline headings, index of first body line, drop-cap letter).

    ``lines`` are the chapter's lines across all pages: the outline sometimes continues
    onto the second page, with the drop-cap letter printed at the top of that page.
    """
    end = None
    for i, line in enumerate(lines[:140]):
        if line.strip().upper() == "FURTHER READING":
            end = i
            break
    if end is None:
        return [], 0, ""
    dropcap = ""
    for i in range(1, end):
        if re.fullmatch(r"[A-Z]", lines[i].strip()):
            dropcap = lines[i].strip()
            break
    start = next(
        (i for i in range(1, end + 1) if _is_caps_heading(lines[i].strip())
         and not re.fullmatch(r"[A-Z]", lines[i].strip())),
        end,
    )
    outline = [
        line.strip() for line in lines[start : end + 1]
        if line.strip() and not re.fullmatch(r"[A-Z]", line.strip())
    ]
    return outline, end + 1, dropcap


def _heading_index(outline: list[str]) -> dict[str, tuple[str, bool]]:
    """Map normalised heading text -> (display text, is_major).

    Outline entries can wrap onto two lines, so each adjacent pair is indexed too.
    """
    index: dict[str, tuple[str, bool]] = {}
    for i, line in enumerate(outline):
        index.setdefault(_norm(line), (line, _is_caps_heading(line)))
        if i + 1 < len(outline):
            joined = f"{line} {outline[i + 1]}"
            index.setdefault(_norm(joined), (joined, _is_caps_heading(line)))
    index.pop("", None)
    return index


def _extract_captions(lines: list[tuple[str, int]]):
    """Split (line, page) pairs into body lines and captions."""
    body: list[tuple[str, int]] = []
    found: list[dict] = []
    current: dict | None = None
    for line, page in lines:
        match = CAPTION_START.match(line.strip())
        if match:
            current = {
                "kind": match.group(1).title(),
                "label": f"{match.group(1).title()} {match.group(2)}",
                "number": match.group(2),
                "lines": [line.strip()],
                "page": page,
                "body_index": len(body),
            }
            found.append(current)
            if len(line) < CAPTION_LINE_MIN:
                current = None
            continue
        if current is not None:
            current["lines"].append(line.strip())
            if len(line) < CAPTION_LINE_MIN:
                current = None
            continue
        body.append((line, page))
    for caption in found:
        caption["text"] = " ".join(caption.pop("lines"))
    return body, found


def _chapter_sections(pages: list[Document], captions: str, drop_back_matter: bool) -> list[Document]:
    base_meta = dict(pages[0].metadata)
    all_lines: list[tuple[str, int]] = [
        (line, doc.metadata.get("page"))
        for doc in pages
        for line in doc.page_content.splitlines()
        if line.strip()
    ]
    outline, body_start, dropcap = _parse_opener([line for line, _ in all_lines])
    headings = _heading_index(outline)

    lines = all_lines[body_start:]
    if dropcap and outline and lines:
        first, page = lines[0]
        lines[0] = (dropcap + first.lstrip(), page)

    if captions == "inline":
        body, found = lines, []
    else:
        body, found = _extract_captions(lines)

    # Split the body on outline headings.
    sections: list[dict] = []
    major, minor = "", ""
    current = {"major": "", "minor": "", "lines": [], "page": base_meta.get("page")}
    i = 0
    while i < len(body):
        line, page = body[i]
        hit = headings.get(_norm(line))
        consumed = 1
        if hit is None and i + 1 < len(body):
            hit = headings.get(_norm(f"{line} {body[i + 1][0]}"))
            consumed = 2 if hit else 1
        if hit is not None:
            sections.append(current)
            text, is_major = hit
            if is_major:
                major, minor = text, ""
            else:
                minor = text
            current = {"major": major, "minor": minor, "lines": [], "page": page}
            i += consumed
            continue
        current["lines"].append((line, page, i))
        i += 1
    sections.append(current)
    sections = [s for s in sections if s["lines"]]

    if drop_back_matter:
        sections = [s for s in sections if s["major"].upper() not in BACK_MATTER]

    separate_docs: list[Document] = []
    if found:
        _place_captions(sections, found, captions, separate_docs, base_meta)

    docs: list[Document] = []
    for section in sections:
        text = "\n".join(entry[0] for entry in section["lines"]).strip()
        if len(text) < 40:
            continue
        meta = dict(base_meta)
        meta["page"] = section["page"]
        meta["page_label"] = str(section["page"] + 1) if isinstance(section["page"], int) else None
        title = " > ".join(part for part in (section["major"], section["minor"]) if part)
        if title:
            meta["section_title"] = title
        docs.append(Document(page_content=text, metadata=meta))
    return docs + separate_docs


def _place_captions(sections, found, mode, separate_docs, base_meta) -> None:
    for caption in found:
        number = re.escape(caption["number"])
        kind = caption["kind"]
        pattern = re.compile(rf"\b{kind}s?\s+(?:[\d.]+[A-Z]?\s*(?:,|and|–|-)\s*)*{number}(?![\d])", re.I)
        target = None
        for s_index, section in enumerate(sections):
            for l_index, (line, _page, pos) in enumerate(section["lines"]):
                if pos >= 0 and pattern.search(line):  # skip captions already placed
                    target = (s_index, l_index)
                    break
            if target:
                break
        if target is None:
            # Never cited: keep it in the section where the PDF printed it.
            target = _section_at(sections, caption["body_index"])
        if target is None:
            continue
        s_index, l_index = target
        section = sections[s_index]
        if mode == "separate":
            meta = dict(base_meta)
            meta["page"] = caption["page"]
            meta["page_label"] = str(caption["page"] + 1) if isinstance(caption["page"], int) else None
            title = " > ".join(p for p in (section["major"], section["minor"]) if p)
            meta["section_title"] = f"{title} > {caption['label']}" if title else caption["label"]
            meta["content_type"] = "caption"
            separate_docs.append(Document(page_content=caption["text"], metadata=meta))
            continue
        # with_reference: insert after the end of the sentence that cites the figure.
        insert_at = l_index
        while insert_at < len(section["lines"]) - 1 and not re.search(
            r"[.!?][)\]”\"]?\s*$", section["lines"][insert_at][0]
        ):
            insert_at += 1
        page = section["lines"][insert_at][1]
        section["lines"].insert(insert_at + 1, (f"[{caption['text']}]", page, -1))


def _section_at(sections, body_index):
    best = None
    for s_index, section in enumerate(sections):
        positions = [pos for _l, _p, pos in section["lines"] if pos >= 0]
        if positions and positions[0] <= body_index:
            best = (s_index, len(section["lines"]) - 1)
    return best
