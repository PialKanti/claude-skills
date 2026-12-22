---
name: pdf-to-azw3
description: Convert a PDF ebook into a clean Kindle AZW3 file with correct chapters, a working contents menu and accurate "time left in chapter/book", then validate it and render a Kindle-screen preview. Use when the user wants a PDF turned into AZW3 or a Kindle book, or wants a converted AZW3 checked or previewed.
---

# PDF to AZW3

Turns a PDF into a reflowable Kindle AZW3 book. It repairs what PDFs leave behind, rebuilds the chapter structure so Kindle's navigation and reading-time estimates are right, validates the file and shows how it will look on the device. One script does all of it. This file says how to run it and how to judge the result.

## How Kindle uses the structure

Get this right first, because it is what readers notice:
- **Time left in chapter** counts to the next entry in the book's contents (the NCX), not to the next heading in the text. Wrong or missing entries make it nonsense. Each extra entry ends a "chapter".
- **Time left in book** counts to the end of the file, back matter included. Notes, a bibliography and an index count as text still to read. No marker that a calibre-built book can carry tells the Kindle where the story ends.
- **Start reading** (where a new book opens) comes from the OPF guide's `text` reference, which becomes EXTH record 116 in the AZW3.

How sure this is:

| Rule | Evidence |
|---|---|
| The chapter countdown ends at the next contents entry | One expert's hedged statement on MobileRead (2020) and user reports. Amazon documents nothing |
| Nested entries (sections) count too | One user report from a 2013 Paperwhite. **Not confirmed on a current Kindle**, which is why the default is `--toc-depth chapters` |
| Without contents entries, "time left in chapter" is greyed out | Several user reports |
| The guide's `text` reference becomes EXTH 116 | Checked in the built files |
| No end-of-book marker is possible | None is documented, and calibre drops `linear="no"` from back-matter files (checked) |
| calibre adds contents pages after the last page | Checked. The script turns this off |

Don't promise the user exact times. Kindle also learns the reader's own speed.

## House command

The conversion starts from the user's standard command:

```bash
ebook-convert input.pdf output.azw3 \
  --output-profile kindle \
  --enable-heuristics \
  --unwrap-factor 0.45 \
  --smarten-punctuation \
  --remove-paragraph-spacing \
  --margin-top 5 --margin-bottom 5 --margin-left 5 --margin-right 5 \
  --level1-toc "//h:h1" --level2-toc "//h:h2" \
  --sr1-search "^\s*\d+\s*$" --sr1-replace ""
```

`scripts/pdf2azw3.py` keeps these settings, but runs them in two passes with a cleanup step in between, because one pass straight from PDF to AZW3 can't repair page-break damage. These settings behave differently, for reasons found by testing on real books:

- **`--unwrap-factor 0.45`** is tried first. If more than 15% of paragraphs still look like single PDF lines, the script retries with 0.3, 0.2 and then 0.1, and keeps the first that works.
- **`--remove-paragraph-spacing`** becomes the same rule written as CSS. Calibre's switch forces the indent onto contents entries and dedications too.
- **`--sr1-search "^\s*\d+\s*$"`** is dropped. It would delete number-only chapter headings ("1", "2"), and in calibre 7 it never matches calibre's markup anyway. The cleanup step removes page numbers and running headers instead, using the PDF's layout. It removes only lines the PDF prints in a page's top or bottom margin, and only when they are page numbers, repeat on nearby pages, or repeat a heading or the book's title. So a running head that changes with each chapter or section is removed too, and never becomes a heading.
- **`--level1-toc` / `--level2-toc`** are replaced by a contents the cleanup step writes itself. Every entry points at the chapter or section heading it names, not at a PDF page. Calibre is told to keep it as it is (`--no-chapters-in-toc --max-toc-links 0 --toc-threshold 0`).

Also added:
- **`--disable-markup-chapter-headings`** in the first pass. Calibre's chapter guessing turns plain contents lines into chapter headings.
- **`--no-inline-toc`** in the second pass. Calibre 7 otherwise appends a "Table of Contents" page after the last page, which counts towards "time left in book". The "Document Outline" page calibre's PDF reader adds is deleted for the same reason.
- **The PDF's own outline** is used for the chapter list when it has one that fits the text. It is read from the PDF itself: when a PDF has no outline, calibre makes up a contents list from its own guesses, and that list is ignored. Chapters the outline lacks are added from the text (`structure.chapters_added`). Without an outline, chapters are found from the PDF's fonts and the text's numbering. `report.json` → `structure.toc_source` says which.

Tell the user about these differences the first time you run the skill.

## What the cleanup step does to the structure

`scripts/cleanup_epub.py` treats the book as one sequence of paragraphs in reading order, across calibre's page-sized files, and then:
- **Finds chapters.** Labels such as Chapter 1 / One / I, Part, Book, Section, Stave, Letter, Prologue, Epilogue, Introduction, Preface, Foreword, Afterword, Conclusion and Appendix are recognised; the label lists are in `scripts/booklib.py`. Chapters may be number + title, title only, or a bare number. From the PDF layout (`scripts/pdflayout.py`) it uses the font size, bold, centring and where a line sits on the page.
- **Builds each chapter opener** as one heading: label + title (+ subtitle). It pulls the title in from the next line or file, and splits off text that was glued to it. A first section that follows stays on the same screen as the opener.
- **Puts one chapter in each file.** Each chapter starts a new screen, and no label or title is left alone on a screen.
- **Links the printed CONTENTS page**: each line becomes a link to its heading.
- **Sorts front, main and back matter**, points "start reading" at the first chapter, and counts the words in each.

## Steps

### 1. Check the tools
```bash
which ebook-convert pdftoppm pdftotext pdftohtml java || true
python3 -c "import bs4, lxml, PIL" 2>/dev/null || pip install --break-system-packages beautifulsoup4 lxml pillow
python3 -c "import epubcheck" 2>/dev/null || pip install --break-system-packages epubcheck
```
If `ebook-convert` is missing, install Calibre (`apt-get install -y calibre` after `apt-get update`). Install Poppler with `apt-get install -y poppler-utils`. Without `pdftohtml` the cleanup step can't see the PDF's fonts, so chapter detection falls back to the text alone. EPUBCheck needs Java. If Java is missing, the EPUB check is reported as skipped and everything else still runs.

### 2. Look at the PDF first
Read the first few pages (title, copyright, contents) to get the real **title, author, publisher, publication date and ISBN**, and to see what kind of PDF it is:
- **Text PDF** (a novel, non-fiction, articles): go ahead.
- **Scanned PDF** (page images, no selectable text): the script warns about this. Conversion gives page pictures, not reflowable text. Tell the user and offer OCR first, or suggest keeping the PDF.
- **Comics, manga, heavy layouts, maths textbooks**: tell the user the result will be weak. Comics are better served by a comic tool such as Kindle Comic Converter, and maths-heavy books are often better left as PDF.

Note how the book labels its chapters and whether it has parts or a printed contents page. You'll compare this with the result.

### 3. Convert
Work on a copy in the working directory, never the upload itself.
```bash
python3 scripts/pdf2azw3.py "<book.pdf>" --out-dir out \
  --title "<Full Title: Subtitle>" --author "<Author Name>" \
  --publisher "<Publisher>" --pubdate YYYY-MM-DD --isbn <ISBN> --tags "Tag1,Tag2" \
  --device kindle10
```
Options:
- `--device`: `kindle10` (600×800, the default), `kindle11`, `paperwhite4`, `paperwhite5`, `oasis` or `scribe`. Use the user's Kindle if you know it.
- `--toc-depth`: `chapters` (the default) or `sections`. See "Contents depth" below.
- `--language`: defaults to `en`.
- `--unwrap`: changes the starting unwrap factor.
- `--no-preview`, `--no-cover`: skip those parts. By default, page 1 of the PDF is used as the cover.
- `--epub`: also build an EPUB 2 copy. Only needed when the user wants Send to Kindle, which rejects AZW3.

Output in `out/`:
- `<Short Title> - <Author>.azw3`: for USB, or the Kindle's browser over Wi-Fi.
- `Kindle Preview - <Short Title>.png`: the preview sheet.
- `Kindle Preview - <Short Title> - chapters.png`: every chapter opener, plus a few contents jumps.
- `report.json`: unwrap attempts, cleanup counts, `structure` (see step 6), validation results.
- `_work/`: the staging EPUB, the fixed EPUB, `headings.json` (every heading found) and each preview screen as a PNG.

File names use only letters, digits, spaces, `.`, `_` and `-`, in the form "Title - Author".

### 4. Validate
`pdf2azw3.py` already runs `scripts/validate.py`. To re-run it alone:
```bash
python3 scripts/validate.py "out/<book>.azw3" --pdf "<book.pdf>"
```
It checks:

| Check | Pass means |
|---|---|
| Format | KF8 / AZW3 (file version 8) |
| DRM / encryption | none |
| Book type | `EBOK`, so it shows under Books, not Docs |
| Title, author, language | present |
| Cover | cover and library thumbnail embedded |
| Table of contents | present |
| Start reading location | set (EXTH 116). WARN if missing |
| Images | none over 5 MB |
| File size | under 50 MB |
| Content check | calibre's book checker finds no errors. IDs calibre invents while reopening an AZW3 are ignored |
| Contents entries land on their headings | every NCX entry points exactly at a heading with the same text. FAIL otherwise |
| Chapter headings carry their titles | no chapter heading is a bare label when the book gives it a title. FAIL otherwise |
| No screen holding only a label or title | from the start of the text on. WARN |
| No generated outline or inline contents page | FAIL if one is found |
| Chapter count matches the outline | WARN when the count differs from the PDF outline's (after merges this step explains) |
| Headings and running heads | WARN when a heading's text is also printed in page margins and something went wrong: the running head is still in the text, became a second heading, or is the only place the PDF prints it. INFO when such running heads were all removed |
| Chapter labels in the PDF have headings | WARN lists labels ("Chapter 4") that `pdftotext` finds on a line of their own but that have no heading in the book. INFO when the book prints none |
| Front matter is at most 5% of the words | WARN when more comes before the start-reading point. Make sure no chapter is in there. A long foreword or a short book can cause it too |
| Words: main text and back matter | INFO: word counts, and the back matter's share |
| EPUBCheck | only with `--epub`: the EPUB has 0 errors and 0 warnings |

Fix every FAIL before delivering. Explain each WARN to the user, or fix it.

### 5. Preview: look at it yourself
Amazon's **Kindle Previewer 3** only runs on Windows and macOS, so here `scripts/preview.py` stands in for it. It lays the book out with calibre at the device's screen size, in greyscale. It runs inside `pdf2azw3.py`. To run it alone:
```bash
python3 scripts/preview.py "out/<book>.azw3" "out/Kindle Preview - <Title>.png" --device kindle10 \
  --headings out/_work/headings.json
```
**Open both sheets with the Read tool and actually look at them.** On the chapters sheet, check that:
- every chapter opens on a new screen with its label and title together, and the text starts below them
- no screen shows only a label, only a title, or a heading with nothing under it
- each contents jump lands on its heading

On the main sheet, look for what validation can't see:
- text still broken into one paragraph per line, or paragraphs split mid-sentence
- a figure in the middle of a sentence
- a heading glued to the start of a paragraph
- running headers, footers or page numbers left in the text

Also open `out/_work/headings.json` and compare the chapter list with the book. Watch for a missing chapter, or a caption or quotation that became a chapter.

If you find something, look at the source paragraph in `out/_work/` and adjust (see Troubleshooting), rebuild, and look again. Only deliver once the screens look right. The preview renderer may leave a section heading at the bottom of a screen even though the CSS asks it to stay with its text. Kindle honours that request, so don't chase it.

### 6. Deliver
Send the AZW3 and the preview sheets with SendUserFile. Then tell the user, briefly:
- **the structure**, from `report.json` → `structure`:
  - how many parts, chapters and sections were found
  - where they came from (`toc_source`: the PDF's outline, or detected from the layout)
  - any `chapters_added`: chapters the PDF's outline lacked
  - any `unmatched_toc` entries: outline entries that match no heading and were left out of the contents
- **where the book opens** (`start_reading`)
- **the back-matter share** (`back_matter_share`, with `words`). For example: *"Notes and index are 18% of the text after the start, so Kindle's 'time left in book' will read about that much high."* Say it whenever the share is above about 5%.
- what was fixed (from `report.json` → `cleanup`, in plain words) and which unwrap factor worked
- the validation result
- how to put it on the Kindle:
  - **USB:** copy the AZW3 into the Kindle's `documents` folder.
  - **Send to Kindle** rejects AZW3. If the user wants that route, rerun with `--epub` and send the EPUB by email, at amazon.com/sendtokindle or from the app. The sender's email has to be on the account's Approved Personal Document E-mail List.
  - **Wi-Fi without Amazon:** serve the AZW3 from the PC (Calibre's content server, `python -m http.server`, or a small PowerShell script) and download it in the Kindle's web browser.
- that the preview uses a stand-in font, and that Kindle Previewer 3 on Windows or Mac gives Amazon's own view: open the file and choose *Kindle E-reader*.

## Contents depth (`--toc-depth`)

| | `chapters` (default) | `sections` |
|---|---|---|
| Go To menu | parts and chapters | parts, chapters and sections |
| Time left in chapter | counts to the next chapter | counts to the next section |
| Section navigation | from the linked printed contents page, or a generated "Contents" page in the front matter when the book prints none | Go To menu |

The default is `chapters` because the available reports say the Kindle counts nested contents entries as chapter boundaries. That would make a section end the "chapter" countdown. The evidence is thin (see "How Kindle uses the structure"), and no test on a current Kindle has settled it. Use `sections` when the user wants sections in the Go To menu more than an accurate chapter countdown, for example in a reference book. `report.json` → `structure.toc_depth` records the choice.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Still one paragraph per line | Rerun with `--unwrap 0.2` or `0.1` |
| Paragraphs run together, or headings merged into the text | Unwrap factor too low. Raise it, for example to `0.35` |
| Page header or book title repeated through the text | It is printed outside the page margin zone, or it repeats too rarely and matches no heading. Check `page_furniture_removed` in `report.json`. Adjust `MARGIN` (or `CONSECUTIVE`) in `pdflayout.py`, or add `--sr2-search "^\s*<Header Text>\s*$" --sr2-replace ""` to `TEXT_OPTS` in `pdf2azw3.py` for this run |
| Chapters not detected, or detected in the wrong place | Check `_work/headings.json`. Add the book's label word to `UNIT_WORDS`, or its heading name to `MAIN_NAMES`, `FRONT_NAMES` or `BACK_NAMES`, in `booklib.py`. Detection thresholds are in `detect_headings` in `structure.py` |
| WARN on front matter, or a chapter label without a heading | A chapter was probably missed. Compare `_work/headings.json` with the PDF, then see the row above |
| `structure.chapters_added` in the report | The PDF's outline lacked these chapters and the text has them. Check that each one is a real chapter |
| `structure.outline_rejected` in the report | The PDF's outline listed far fewer chapters than the text has, so chapters were detected instead. Check the count |
| Entries in `structure.unmatched_toc` | Those outline entries match no heading in the text. Check them against the PDF. Usually the outline is wrong |
| A caption or quotation became a chapter | It was set in large type. `drop_captions` in `structure.py` removes sentence-like titles between numbered chapters. Extend it if the book needs it |
| Contents lines not linked | They are listed in `structure.toc_lines_unmatched`. Contents lines are matched by text, and `TOC_LINE` in `structure.py` strips dot leaders and page numbers |
| Blank cover, or the wrong cover | Use `--no-cover`, or replace `_work/cover.jpg` and rebuild |
| Index entries run together | Index lines that end in page numbers are kept apart. If an index uses another layout, check `INDEX_LINE` in `cleanup_epub.py` |
| Odd symbols for maths or special characters | The PDF's text layer is wrong. Tell the user. This can't be fixed by converting |
| `ebook-convert` crashes building EPUB 3 (with `--epub`) | Already avoided: the script builds EPUB 2, which Send to Kindle accepts |

## Notes
- Converting a book the user owns, for their own reading, is fine. Don't publish or share the converted book anywhere for them.
- How long it takes depends on the book: about a minute for a 300-page book, mostly spent on the preview render.
