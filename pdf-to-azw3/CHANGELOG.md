# Changelog

## 2.0.1 — 2026-12-22

Fixes four bugs that gave wrong chapters while every check passed.

### Fixed
- **A PDF without an outline could lose chapters.** calibre's guessed contents were taken for the PDF's outline, so a book could open at Chapter Two. The outline is now read from the PDF itself. Chapters that a real outline lacks are added from the text (`structure.chapters_added`).
- **Number-only and title-only chapters were missed** after a page number or running head was removed at the end of a calibre file. The page anchor it carried was left between blocks and ignored. Anchors now move to the next block in reading order, across files.
- **Running heads that change with the chapter or section stayed in the text**, split paragraphs and could become headings. A margin line is now also removed when it repeats on three pages in a row (or every second page), or repeats a heading, an outline label or the book's title. Heads glued into a paragraph at a page break are cut out.
- **A Part could take the next chapter's numeral as its title** ("PART ONE: I"). A Part no longer takes another entry's heading, and a chapter label or bare number is never a title.

### Added
- Three checks, all warnings: running heads left in the text or taken for headings, chapter labels in the PDF without a heading, and front matter over 5% of the words. `validate.py` takes `--pdf` for the first two.
- `SKILL.md` summarises the evidence on Kindle's "time left", because `docs/` is not packaged.

### Changed
- The cleanup step is much faster on long books (about 2 seconds instead of 40 for *A Christmas Carol*).

### Development
- Nine more fixture PDFs and unit tests for each bug and check. The end-to-end conversions and the Gutenberg books run side by side.

## 2.0.0 — 2026-12-22

Chapters, contents navigation and Kindle's "time left" are now right for any text PDF, by general rules tested on several layouts.

### Structure
- The cleanup step works on the whole book as one sequence in reading order, across calibre's page-sized files. Empty files are removed.
- One text normaliser (`booklib.norm`) for every comparison. It handles case, ellipses, quotes, dashes, whitespace and trailing footnote digits. Labels from 1 to 250 characters are accepted.
- Chapter detection covers:
  - Chapter 1 / One / I; Part, Book, Section, Stave, Letter and more
  - Prologue, Epilogue, Introduction, Preface, Foreword, Afterword, Conclusion, Appendix
  - number + title, title only, or number only
- The PDF outline is used when it fits the text. Otherwise chapters are detected from the PDF's fonts and positions (`pdftohtml -xml`).
- Each chapter opener is one heading (label + title + subtitle) that starts a new screen. A title on the next line or file is pulled in, and text glued after it is split off. Each chapter is its own file, so no label or title is left alone on a screen.
- Page numbers and running headers are removed by their position in the PDF's margins. A number-only chapter heading is kept.
- Printed contents lines are linked to their headings.

### Contents (NCX) and Kindle
- Every contents entry points exactly at its heading. Entries that match no heading are reported in `report.json` → `structure.unmatched_toc`.
- New `--toc-depth chapters|sections` (default `chapters`), with the evidence in `docs/kindle-time-left.md`.
- The start-reading location is set at the first chapter and checked in the AZW3 (EXTH 116).
- The generated "Document Outline" page and calibre's inline "Table of Contents" are gone (`--no-inline-toc`). Both counted towards "time left in book".
- `report.json` → `structure` reports word counts for front, main and back matter, and the back-matter share.

### Checks and preview
- New `check_structure.py`, run by `validate.py`:
  - every contents entry is on its heading
  - chapter headings carry their titles
  - no lone label or title screens
  - no generated pages
  - the chapter count matches the outline
  - word counts
- `validate.py` checks the start-reading location.
- `preview.py` renders a second sheet with every chapter opener and a few contents jumps.

### Differences from the house command (see SKILL.md)
- `--sr1-search` (number-only lines) is dropped.
- The ToC XPaths are replaced by the NCX the cleanup step writes.
- `--no-inline-toc` is added.

### Development
- Tests in `tests/`:
  - five reportlab fixture PDFs
  - unit tests for the normaliser, cross-file processing and NCX retargeting
  - Kindle probe books
  - a Gutenberg smoke test
- A Docker image (`tools/docker/`) for Calibre and Poppler on any OS.
- `tests/` is left out of the packaged skill.

## 1.0.0

First release: two-pass conversion with page-break repair, validation and a Kindle preview.
