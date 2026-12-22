# pdf-to-azw3

Converts a PDF ebook into a clean Kindle **AZW3** file, validates it, and renders a preview of how it will look on a Kindle screen.

![Kindle preview sheet](docs/preview-example.png)

## Why this exists

Converting a PDF straight to AZW3 with one `ebook-convert` command often gives a poor result:

- every printed line becomes its own paragraph
- paragraphs break wherever a PDF page ended, and some PDFs repeat a line at the top of the next page
- figures land in the middle of a sentence
- section headings get glued to the start of the next paragraph
- chapter titles look like plain text, and contents entries are indented like body text
- the contents menu points at PDF pages instead of chapters, a chapter's label and title end up on separate screens, and generated pages are added after the last page. Kindle's "time left in chapter" and "time left in book" are then wrong

This skill keeps a standard set of `ebook-convert` options but splits the work into two passes, with a cleanup step in between that repairs those problems. It then checks the file and shows sample screens, so problems are found before the book reaches the Kindle.

## What it does

1. **Converts the PDF to an intermediate EPUB** using the text options: heuristics, smart punctuation, and an unwrap factor of 0.45. If more than 15% of paragraphs still look like single printed lines, it retries with 0.3, 0.2 and then 0.1, and keeps the first that works. Calibre's own chapter guessing is turned off, because it turns contents lines into chapter breaks; the cleanup step finds chapters instead.
2. **Cleans up** the EPUB with `cleanup_epub.py`, treating the book as one sequence in reading order:
   - removes page numbers and running headers, using the PDF's layout (`pdftohtml`)
   - joins paragraphs split at page breaks, and moves figures out of sentences
   - finds parts, chapters and sections, from the PDF's outline when it has a usable one, otherwise from fonts and numbering
   - makes each chapter opener one heading (label + title), one chapter per file
   - writes the contents (NCX) with every entry on its heading, and links the printed contents page
   - sorts front, main and back matter, and sets the start-reading location
3. **Builds the AZW3** using the layout options: the `kindle` output profile, 5pt margins, the book's details, and page 1 of the PDF as the cover. Calibre is told to keep the contents as written and not to add its own contents page.
4. **Validates** the AZW3 with `validate.py`: format, DRM, book type, details, cover, contents, start reading, images, size, calibre's content checker, and structure checks (`check_structure.py`).
5. **Renders a preview** with `preview.py`: sample screens at the Kindle's exact resolution, in greyscale, plus a second sheet with every chapter opener and a few contents jumps.

## Use it in Claude

1. Add the skill. Upload `pdf-to-azw3.skill` from the [Releases](../../releases) page, or build it with `../tools/package-skill.sh pdf-to-azw3`, on Claude's **Plugins** page under **Add › Upload plugin**.
2. In a chat, attach a PDF and type:
   ```
   /pdf-to-azw3
   ```
   or ask in plain words: *"Convert this PDF to AZW3 for my Kindle."*
3. You can add instructions after the command:
   ```
   /pdf-to-azw3 for my Paperwhite, also make an EPUB
   ```

Claude installs the tools it needs, runs the conversion, looks at the preview screens, fixes anything that looks wrong, and gives back the AZW3 and the preview sheet.

## Run it yourself

### Requirements

| Tool | Used for | Install |
|---|---|---|
| Python 3.9+ | the scripts | python.org |
| [Calibre](https://calibre-ebook.com) | `ebook-convert`, `calibre-debug` | `sudo apt install calibre`, or the installer on Windows and macOS |
| Poppler | `pdftoppm`, `pdftotext`, `pdftohtml`, `pdfinfo`, `pdfimages` | `sudo apt install poppler-utils`, `brew install poppler`, or Poppler for Windows |
| Python packages | HTML cleanup, preview images | `pip install -r requirements.txt` |
| Java (optional) | EPUBCheck, only with `--epub` | any JRE 11+ |

### Command

```bash
python3 scripts/pdf2azw3.py "book.pdf" --out-dir out \
  --title "Full Title: Subtitle" \
  --author "Author Name" \
  --publisher "Publisher" --pubdate 2018-02-06 --isbn 9780000000000 \
  --tags "Tag1,Tag2" \
  --device kindle10
```

Only the PDF path is required. Without `--title` and `--author`, the details are read from the PDF.

### Options

| Option | Default | Meaning |
|---|---|---|
| `--out-dir` | `.` | Where the results go |
| `--title`, `--author` | from the PDF | Book details shown in the Kindle library |
| `--publisher`, `--pubdate`, `--isbn`, `--tags` | none | Optional book details |
| `--language` | `en` | Language code, such as `bn` for Bengali |
| `--unwrap` | `0.45` | Starting unwrap factor. Lower values join more lines |
| `--device` | `kindle10` | Preview size: `kindle10`, `kindle11`, `paperwhite4`, `paperwhite5`, `oasis`, `scribe` |
| `--epub` | off | Also build an EPUB 2 copy for Send to Kindle, which rejects AZW3 |
| `--no-cover` | off | Don't use page 1 of the PDF as the cover |
| `--toc-depth` | `chapters` | `chapters`: the contents menu lists parts and chapters, so "time left in chapter" counts to the next chapter. `sections`: sections are listed too, and each one ends the chapter countdown. See [SKILL.md](SKILL.md) |
| `--no-preview` | off | Skip the preview, which is the slowest step |

### Output

```
out/
├── Title - Author.azw3              the Kindle book
├── Kindle Preview - Title.png       preview sheet
├── Kindle Preview - Title - chapters.png   every chapter opener and a few contents jumps
├── report.json                      unwrap attempts, cleanup counts, structure, validation results
└── _work/                           intermediate files, headings.json, single preview screens
```

### Validation checks

| Check | Pass means |
|---|---|
| Format | KF8 / AZW3 (file version 8) |
| DRM / encryption | none |
| Book type | `EBOK`, so it shows under **Books**, not **Docs** |
| Title, author, language | present |
| Cover | cover and library thumbnail embedded |
| Table of contents | present |
| Start reading location | set (EXTH 116) |
| Images | none over 5 MB |
| File size | under 50 MB |
| Content check | calibre's book checker finds no errors |
| Contents entries land on their headings | every contents entry points exactly at its heading |
| Chapter headings carry their titles | no bare "Chapter 4" when the chapter has a title |
| No screen holding only a label or title | warning only |
| No generated outline or inline contents page | calibre's extra pages are gone |
| Chapter count matches the outline | warning only |
| Headings and running heads | warning only: a running head is still in the text or became a heading |
| Chapter labels in the PDF have headings | warning only: a printed "Chapter 4" has no heading |
| Front matter is at most 5% of the words | warning only: a chapter may have been taken for front matter |
| Words | front, main and back matter, and the back matter's share |
| EPUBCheck | with `--epub` only: 0 errors and 0 warnings |

`report.json` → `structure` gives the chapter and section counts, outline entries that matched no heading, the start-reading location and the word counts. Kindle's "time left in book" counts back matter (notes, index) as text still to read, so a large back-matter share makes it read high.

## Putting the book on a Kindle

- **USB:** copy the `.azw3` into the Kindle's `documents` folder.
- **Wi-Fi, without Amazon:** serve the folder from your computer, for example with `python -m http.server 8000`, then open `http://<computer-ip>:8000` in the Kindle's web browser and tap the file.
- **Send to Kindle:** this route does not accept AZW3. Run with `--epub` and send the EPUB instead.

## Limits

- **Scanned PDFs** (page images, no text) can't become reflowable text. The script warns about this; run OCR first.
- **Comics, maths and complex layouts** convert poorly. Comic tools such as Kindle Comic Converter, or keeping the PDF, often work better.
- **The preview is an approximation.** It uses calibre's renderer and a stand-in serif font. Amazon's [Kindle Previewer 3](https://www.amazon.com/Kindle-Previewer/b?node=21381691011) on Windows or macOS shows Amazon's own rendering.
- **The cleanup rules are heuristics.** They were tuned on real books but can miss a pattern. The Troubleshooting table in [SKILL.md](SKILL.md) lists the usual fixes.

## Files

| File | Role |
|---|---|
| `SKILL.md` | Instructions Claude follows when the skill is used |
| `scripts/pdf2azw3.py` | Runs the whole pipeline |
| `scripts/cleanup_epub.py` | Repairs page-break damage and figures, then calls `structure.py` |
| `scripts/structure.py` | Chapters, openers, contents (NCX), printed-contents links, front/back matter |
| `scripts/booklib.py` | Text normaliser, chapter-label patterns, EPUB reading and writing |
| `scripts/pdflayout.py` | Reads fonts and positions from the PDF (`pdftohtml -xml`) |
| `scripts/validate.py` | Checks the AZW3 (and the EPUB with `--epub`) |
| `scripts/check_book.py` | Runs calibre's content checker; called by `validate.py` |
| `scripts/check_structure.py` | Structure checks; called by `validate.py` |
| `scripts/preview.py` | Renders the Kindle preview sheets |
| `requirements.txt` | Python packages |
| `CHANGELOG.md` | Changes by version |
| `examples/make_sample_pdf.py` | Builds `examples/sample-book.pdf`, a short original book for testing |
| `tests/` | Unit tests, fixture PDFs, the Kindle probe books and a Gutenberg smoke test (not packaged) |
| `docs/preview-example.png` | The preview image in this README |
| `docs/kindle-time-left.md` | Evidence on how Kindle computes "time left", and the device test |

## Try it on the sample

```bash
pip install -r requirements.txt
python3 scripts/pdf2azw3.py examples/sample-book.pdf --out-dir out
```

The sample is a short original book with a contents page, chapters, section headings, a figure and page numbers. The preview at the top of this page was made from it. To rebuild it, run `pip install reportlab matplotlib` and then `python3 examples/make_sample_pdf.py`.

## Tests

The tests need Calibre and Poppler, so the simplest way to run them is the repository's Docker image:

```bash
tools/run-in-docker.sh python3 -m pytest pdf-to-azw3/tests -q      # from the repository root
tools/run-in-docker.sh bash pdf-to-azw3/tests/smoke/gutenberg.sh    # downloads 3 public-domain books
```

The end-to-end tests build 14 fixture PDFs with reportlab and check each conversion's structure. `tests/fixtures/make_fixtures.py` covers different layouts: with and without an outline, parts, title-only and number-only chapters, running heads that change by chapter, section or page side, and an outline that lacks chapters. `tests/fixtures/review_fixtures.py` has the five books that showed the bugs fixed in 2.0.1. Locally, install `pytest` and `reportlab` too.

Only convert books you own, for your own reading.
