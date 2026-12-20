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

This skill keeps a standard set of `ebook-convert` options but splits the work into two passes, with a cleanup step in between that repairs those problems. It then checks the file and shows sample screens, so problems are found before the book reaches the Kindle.

## What it does

1. **Converts the PDF to an intermediate EPUB** using the text options: heuristics, smart punctuation, page-number removal, and an unwrap factor of 0.45. If more than 15% of paragraphs still look like single printed lines, it retries with 0.3, 0.2 and then 0.1, and keeps the first that works. Calibre's own chapter guessing is turned off, because it turns contents lines into chapter breaks; the cleanup step finds chapters instead.
2. **Cleans up** the EPUB with `cleanup_epub.py`.
3. **Builds the AZW3** using the layout options: the `kindle` output profile, 5pt margins, the book's details, and page 1 of the PDF as the cover. It keeps the PDF's own table of contents; if the PDF has none, it builds one from the chapter and section headings.
4. **Validates** the AZW3 with `validate.py`: format, DRM, book type, details, cover, table of contents, images, size, and calibre's content checker.
5. **Renders a preview** with `preview.py`: sample screens at the Kindle's exact resolution, in greyscale.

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
| Poppler | `pdftoppm`, `pdftotext`, `pdfinfo`, `pdfimages` | `sudo apt install poppler-utils`, `brew install poppler`, or Poppler for Windows |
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
| `--no-preview` | off | Skip the preview, which is the slowest step |

### Output

```
out/
├── Title - Author.azw3              the Kindle book
├── Kindle Preview - Title.png       preview sheet
├── report.json                      unwrap attempts, cleanup counts, validation results
└── _work/                           intermediate files and single preview screens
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
| Images | none over 5 MB |
| File size | under 50 MB |
| Content check | calibre's book checker finds no errors |
| EPUBCheck | with `--epub` only: 0 errors and 0 warnings |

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
| `scripts/cleanup_epub.py` | Repairs page-break damage, figures, headings, chapter openers |
| `scripts/validate.py` | Checks the AZW3 (and the EPUB with `--epub`) |
| `scripts/check_book.py` | Runs calibre's content checker; called by `validate.py` |
| `scripts/preview.py` | Renders the Kindle preview sheet |
| `requirements.txt` | Python packages |
| `examples/make_sample_pdf.py` | Builds `examples/sample-book.pdf`, a short original book for testing |
| `docs/preview-example.png` | The preview image in this README |

## Try it on the sample

```bash
pip install -r requirements.txt
python3 scripts/pdf2azw3.py examples/sample-book.pdf --out-dir out
```

The sample is a short original book with a contents page, chapters, section headings, a figure and page numbers. The preview at the top of this page was made from it. To rebuild it, run `pip install reportlab matplotlib` and then `python3 examples/make_sample_pdf.py`.

Only convert books you own, for your own reading.
