---
name: pdf-to-azw3
description: Convert a PDF ebook into a clean Kindle AZW3 file, validate it and render a Kindle-screen preview. Use when the user wants a PDF turned into AZW3 or a Kindle book, or wants a converted AZW3 checked or previewed.
---

# PDF to AZW3

Turns a PDF into a reflowable Kindle AZW3 book, fixes what PDFs leave behind, validates the file and shows how it will look on the device. One script does all of it; this file says how to run it and how to judge the result.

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

`scripts/pdf2azw3.py` keeps every one of these settings but runs them in two passes with a cleanup step in between, because one pass straight from PDF to AZW3 can't repair page-break damage. Three settings behave differently, for reasons found by testing on real books:

- **`--unwrap-factor 0.45`** is tried first. If more than 15% of paragraphs still look like single PDF lines (ending mid-sentence, with the next starting lowercase), the script retries with 0.3, then 0.2, then 0.1 and keeps the first one that works. At 0.45 a typical book comes out with one paragraph per printed line.
- **`--remove-paragraph-spacing`** becomes the same rule written as CSS (first-line indent, no gap between paragraphs). Calibre's switch forces the indent onto every paragraph, including contents entries and dedications; the CSS lets those opt out.
- **`--level1-toc` / `--level2-toc`** are passed as `//h:h1|//h:h2` and `//h:h3`, because the cleanup step turns chapters into h2 and sections into h3. They're only used when the PDF has no table of contents of its own; otherwise the book's own contents is kept.

Two more choices made the same way:
- **`--disable-markup-chapter-headings`** is added in the first pass. Calibre's chapter guessing turns plain contents lines into chapter headings and splits the book at them. `cleanup_epub.py` finds chapter openers itself.
- **Table of contents:** the PDF's own contents (its outline) is kept when it has one. When it doesn't, the script adds `--use-auto-toc`, so the contents is built from the chapter (h2) and section (h3) headings. `report.json` → `toc_source` says which was used.

Tell the user about these differences the first time you run the skill.

## Steps

### 1. Check the tools
```bash
which ebook-convert pdftoppm pdftotext java || true
python3 -c "import bs4, lxml, PIL" 2>/dev/null || pip install --break-system-packages beautifulsoup4 lxml pillow
python3 -c "import epubcheck" 2>/dev/null || pip install --break-system-packages epubcheck
```
If `ebook-convert` is missing, install Calibre (`apt-get install -y calibre` after `apt-get update`). EPUBCheck needs Java. If Java is missing, the EPUB check is reported as skipped and everything else still runs.

### 2. Look at the PDF first
Read the first few pages (title, copyright, contents) to get the real **title, author, publisher, publication date and ISBN**, and to see what kind of PDF it is:
- **Text PDF** (a novel, non-fiction, articles): go ahead.
- **Scanned PDF** (page images, no selectable text): the script warns about this. Conversion gives page pictures, not reflowable text. Tell the user and offer OCR first, or suggest keeping the PDF.
- **Comics, manga, heavy layouts, maths textbooks**: tell the user the result will be weak. Comics are better served by a comic tool such as Kindle Comic Converter, and maths-heavy books are often better left as PDF.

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
- `--language`: defaults to `en`.
- `--unwrap`: changes the starting unwrap factor.
- `--no-preview`, `--no-cover`: skip those parts. By default, page 1 of the PDF is used as the cover.
- `--epub`: also build an EPUB 2 copy. Only needed when the user wants Send to Kindle, which rejects AZW3.

Output in `out/`:
- `<Short Title> - <Author>.azw3`: for USB, or the Kindle's browser over Wi-Fi.
- `Kindle Preview - <Short Title>.png`: the preview sheet.
- `report.json`: unwrap attempts, cleanup counts, validation results.
- `_work/preview_pages/`: each preview screen as its own PNG.

File names use only letters, digits, spaces, `.`, `_` and `-`, in the form "Title - Author".

### 4. Validate
`pdf2azw3.py` already runs `scripts/validate.py`. To re-run it alone:
```bash
python3 scripts/validate.py "out/<book>.azw3"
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
| Images | none over 5 MB |
| File size | under 50 MB |
| Content check | calibre's book checker finds no errors. IDs calibre invents while reopening an AZW3 are ignored, because they aren't in the file |
| EPUBCheck | only with `--epub`: the EPUB has 0 errors and 0 warnings |

Fix every FAIL before delivering. Explain each WARN to the user, or fix it.

### 5. Preview: look at it yourself
Amazon's **Kindle Previewer 3** only runs on Windows and macOS, so here `scripts/preview.py` stands in for it. It lays the book out with calibre at the device's screen size, in greyscale, and picks the cover, title page, contents, first chapter, figures and a text page. It runs inside `pdf2azw3.py`. To run it alone:
```bash
python3 scripts/preview.py "out/<book>.azw3" "out/Kindle Preview - <Title>.png" --device kindle10
```
**Open the sheet and the individual screens with the Read tool and actually look at them.** Validation can't see these problems:
- text still broken into one paragraph per line, or paragraphs split mid-sentence
- a figure in the middle of a sentence
- a heading glued to the start of a paragraph
- contents entries indented, or wrapping badly
- running headers, footers or page numbers left in the text
- chapter titles that look like plain text, or chapters that don't start on a new page

If you find something, look at the source paragraph in `out/_work/stage/` and adjust (see Troubleshooting), rebuild, and look again. Only deliver once the screens look right.

### 6. Deliver
Send the AZW3 and the preview sheet with SendUserFile. Then tell the user, briefly:
- what was fixed (from `report.json` → `cleanup`, in plain words) and which unwrap factor worked
- the validation result
- how to put it on the Kindle:
  - **USB:** copy the AZW3 into the Kindle's `documents` folder.
  - **Send to Kindle** rejects AZW3. If the user wants that route, rerun with `--epub` and send the EPUB by email, at amazon.com/sendtokindle or from the app. The sender's email has to be on the account's Approved Personal Document E-mail List.
  - **Wi-Fi without Amazon:** serve the AZW3 from the PC (Calibre's content server, `python -m http.server`, or a small PowerShell script) and download it in the Kindle's web browser.
- that the preview uses a stand-in font, and that Kindle Previewer 3 on Windows or Mac gives Amazon's own view: open the file and choose *Kindle E-reader*.

## Troubleshooting

| Symptom in the preview | Fix |
|---|---|
| Still one paragraph per line | Rerun with `--unwrap 0.2` or `0.1` |
| Paragraphs run together, or headings merged into the text | Unwrap factor too low. Raise it, for example to `0.35` |
| Page header or book title repeated through the text | Add `--sr2-search "^\s*<Header Text>\s*$" --sr2-replace ""` to `TEXT_OPTS` in `pdf2azw3.py` for this run |
| Chapter openers not detected | Add the book's pattern, such as `Chapter One` or `Part 1`, to `LABEL` in `cleanup_epub.py` |
| Blank cover, or the wrong cover | Use `--no-cover`, or replace `_work/cover.jpg` and rebuild |
| Index entries run together | Index lines that end in page numbers are kept apart. If an index uses another layout, check `index_line` in `cleanup_epub.py` |
| A number at the end of a paragraph went missing | Only a number equal to the page that just ended is removed. If a real number was lost, check `page_numbers_removed` in `report.json` and the merge code in `cleanup_epub.py` |
| Odd symbols for maths or special characters | The PDF's text layer is wrong. Tell the user. This can't be fixed by converting |
| `ebook-convert` crashes building EPUB 3 (with `--epub`) | Already avoided: the script builds EPUB 2, which Send to Kindle accepts |

## Notes
- Converting a book the user owns, for their own reading, is fine. Don't publish or share the converted book anywhere for them.
- How long it takes depends on the book: about a minute for a 300-page book, mostly spent on the preview render.
