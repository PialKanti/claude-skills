# How Kindle computes "time left", and what the converter does about it

This note records the evidence behind three choices in `pdf2azw3.py`:
- the default `--toc-depth`
- the start-reading location
- the absence of an end-of-content marker

Keep it up to date when new device readings come in.

## What Kindle does (summary)

- Kindle learns the reader's speed from page turns and multiplies it by the amount of text left.
- **Time left in book** counts to the end of the file. Back matter (notes, bibliography, index), and any generated pages after them, are counted as text still to read.
- **Time left in chapter** counts to the start of the next "chapter". The firmware takes chapter starts from the logical table of contents (the NCX), not from headings in the text. With no usable NCX, the option is greyed out.
- **Start reading:** the OPF `<guide><reference type="text">` becomes EXTH record 116 (`StartOffset`) in the AZW3. The Kindle opens a new book there.

## Sources

| Claim | Source | Strength |
|---|---|---|
| Next chapter = next content pointed to by an NCX entry | jhowell, MobileRead, 2020-04-20, [t=329085](https://www.mobileread.com/forums/showthread.php?t=329085): *"I believe that the Kindle firmware considers the start of the next chapter to be the next content in the book that is pointed to by an entry in the logical table of contents (NCX)."* | Expert opinion, hedged, no test |
| Extra headings distort the chapter estimate ("chapter complete" on every page turn) | LoganW, same thread (Touch, PW, Voyage, Oasis 2) | User report, no firmware versions |
| Nested NCX entries are counted by "time left in chapter" on a Paperwhite | santosha, MobileRead, 2013-07-05, [t=217339](https://www.mobileread.com/forums/showthread.php?t=217339): *"The 'Reading time left in chapter' on the PW also seems to be correctly reading all the points."* | One device, 2013 firmware |
| Progress-bar markers show only top-level NCX entries (older Kindles, in Kindle Previewer) | same post | Old, not on current devices |
| Without an NCX, "time left in chapter" is greyed out | [MobileRead t=277140](https://www.mobileread.com/forums/showthread.php?t=277140), [KBoards](https://kboards.com/index.php?topic=200785.0) | Several user reports |
| EXTH 116 = "startreading: position at which to open when first opened" | [MobileRead wiki, MOBI](https://wiki.mobileread.com/wiki/MOBI) | Format documentation |
| No EXTH record marks an end of content or end of book | same table ("ones found so far": 115 sample, 121 KF8 boundary, 125 resource count…) | Absence in the documentation, not proof |

Amazon publishes no documentation of these rules. The Kindle Publishing Guidelines only require an NCX and recommend a start-reading location.

## Reproducible checks run here (calibre 7.6, Docker ubuntu:24.04)

1. **The guide `type="text"` reference becomes `StartOffset (116)`.** Check with `calibre-debug --inspect-mobi` on each probe (`tests/kindle_probe/make_probe.py`). Confirmed.
2. **Non-linear spine items** (`linear="no"`), a possible way to keep back matter out of the reading flow, do not survive: calibre's AZW3 writer makes every item linear, as a round trip to EPUB shows. **No end-of-content marker is available** to a calibre-built sideloaded KF8 book. The converter therefore doesn't try to add one. It reports the back-matter share instead, so the user knows how much "time left in book" overstates.
3. **calibre 7.6 always appends an inline "Table of Contents"** to AZW3 output unless `--no-inline-toc` is given. Its PDF input also adds a "Document Outline" page. Both land after the index. Confirmed on the fixture baselines.

## Device test (probe books)

Build with `tools/run-in-docker.sh python3 pdf-to-azw3/tests/kindle_probe/make_probe.py pdf-to-azw3/tests/out/probe`.

Word counts: front 300 · Ch 1 = 1.1 (600) + 1.2 (600) + 1.3 (4800) · Ch 2 6000 · Ch 3 3000 · Notes 6000.

| Probe | NCX |
|---|---|
| A flat | Ch1, Ch2, Ch3, Notes |
| B nested | Ch1 > 1.1, 1.2, 1.3; Ch2; Ch3; Notes |
| C parts | Part One > (Ch1 > 1.1–1.3, Ch2); Part Two > Ch3; Notes |

Steps, for each probe:
1. Copy the AZW3 to the Kindle's `documents` folder over USB, then eject.
2. Open the book. **Note where it opens** (it should be "Chapter 1", not "About this probe").
3. Turn about 10 pages forward and back, so the Kindle learns a speed.
4. Set the reading-progress display (tap the bottom-left corner) to *Time left in chapter*.
5. Use *Go To* and jump to each row below. Note the reading, then switch to *Time left in book* and note that too.
6. Note how many chapter markers (ticks) the progress bar shows, if your model shows them.

| Jump to | If nested entries are boundaries, chapter-time ≈ | If they are not ≈ |
|---|---|---|
| B: 1.1 | 600 words (1.1 only) | 6000 (all of Ch 1) |
| B: 1.3 | 4800 | 4800 |
| C: Chapter 1 | 600 (to 1.1) or 6000 (to Ch 2) | 12000 (to Part Two) if only top-level counts |
| A: Chapter 1 (control) | 6000 | 6000 |

"Time left in book" from Chapter 1 should be ∝ 21000 words (it includes Notes). The ratio chapter ÷ book removes the reading speed. For example, B at 1.1: ≈ 0.03 if sections count, ≈ 0.29 if not.

### Results

_To be filled in from the device test. Record the model, firmware (Settings › Device info) and each reading._

| Probe / jump | Time left in chapter | Time left in book | Progress-bar ticks |
|---|---|---|---|
| | | | |

## Decision

See SKILL.md → "Contents depth". The default follows the device results above. Until results are recorded, the default is `chapters`, because both sources that address the question say nested entries are counted. With `sections` in the NCX, a section would end the "chapter" countdown.
