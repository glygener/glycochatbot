# Source metadata (chapter citations)

Answers cite **chapters** from *Essentials of Glycobiology, Fourth Edition* (NCBI Bookshelf), not PDF page numbers.

## Fields on each chunk

| Field | Meaning |
|-------|---------|
| `book_name` | Essentials of Glycobiology, Fourth Edition |
| `chapter_number` | 1–60 (absent for front matter and the glossary) |
| `chapter_name` | Title from `config/chapter_urls.json` |
| `chapter_url` | NCBI chapter link (`https://www.ncbi.nlm.nih.gov/books/NBK…/`) |
| `section` | `chapter`, `study_guide`, `glossary` or `front_matter` |

Every chunk's text also starts with a heading such as `[Chapter 9: N-Glycans]`, so the chapter is part of the embedding.

Book hub: https://www.ncbi.nlm.nih.gov/books/NBK579918/

## Other books and papers

Every other PDF in the `CORPUS_PATH` folder gets `other_book: true` and its own `book_name`.

| Kind | `doc_type` | Chapter fields | Cited as |
|------|------------|----------------|----------|
| Paper (under 60 pages) | `paper` | none | Paper 1 |
| Book with PDF bookmarks | `book` | its own numbers and names | Book 2, Ch. 3 |
| Book without bookmarks | `book` | none | Book 2 |

The numbers are given per answer and repeated in its Sources list; the textbook is Book 1 when
it is cited. When all citations are chapters of one book, the text just says "Ch. 9".

Titles, links and the type can be set in `books.json` (see the README). Chapter numbers belong to their
book: Chapter 3 of another book is never linked, ranked or merged with Chapter 3 of the textbook.
Routing by chapter topic (below) applies to the textbook only.

## Catalog

`config/chapter_urls.json` lists all 60 chapters and the glossary, each with its own NCBI link. The NBK accession numbers come from NCBI's PubMed E-utilities records for the 4th edition. Previously only Chapter 1 had a real link; chapters 2–60 pointed at the generic `/books/n/glyco4/` page.

Each chapter can also list lowercase `aliases` (for example `"o-glycans"`, `"mucins"` for Chapter 10). When a question contains a chapter title or alias, retrieval also searches that chapter directly and boosts it in ranking.

The backend resolves chapter names and links from the catalog **at answer time**, so catalog fixes take effect without re-ingesting. Re-ingest only when the corpus or chunking changes.

## How citations are built

1. The model cites sources only by number (`"source_id": 2`). It never writes chapter names or URLs.
2. The backend maps each number to its chunk and the chunk's chapter, then looks up the name and link in the catalog.
3. Chapters the model cited are listed under **Sources**; other chapters among the retrieved passages are listed under **Related chapters**.
4. Refusals and session replies (name, recap) show no source footer.

## Footer example

```text
Sources:
- Essentials of Glycobiology, Fourth Edition, Chapter 9: N-Glycans
  https://www.ncbi.nlm.nih.gov/books/NBK579964/

Related chapters:
- Essentials of Glycobiology, Fourth Edition, Chapter 3: Oligosaccharides and Polysaccharides
  https://www.ncbi.nlm.nih.gov/books/NBK579972/
```
