#!/usr/bin/env python3
"""PDF -> Kindle AZW3, validated and previewed (EPUB copy optional with --epub).

Pipeline
  1. PDF -> staging EPUB with the text options of the house command
     (heuristics, unwrap factor, smart punctuation, page-number removal).
     If the unwrap factor leaves the text as one paragraph per PDF line,
     retry with a lower factor.
  2. cleanup_epub.py repairs what PDFs leave behind: paragraphs split at page
     breaks, words repeated across a page break, figures dropped mid-sentence,
     headings glued to body text, chapter openers, contents entries.
  3. Staging EPUB -> AZW3 with the layout options of the house command
     (kindle output profile, 5pt margins, ToC levels).
  4. validate.py checks both files.
  5. preview.py renders sample screens at the device's resolution.

Usage
  python3 pdf2azw3.py book.pdf --out-dir out/ [--title T] [--author A]
      [--language en] [--unwrap 0.45] [--device kindle10] [--epub]
      [--isbn N] [--publisher P] [--pubdate YYYY-MM-DD] [--tags "a,b"]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))

# The house command, split into the part that acts on the PDF text and the
# part that acts on the finished book.
TEXT_OPTS = [
    '--enable-heuristics',
    # Calibre's chapter guessing turns contents lines into chapter headings and
    # splits the book there; cleanup_epub.py detects chapters more reliably.
    '--disable-markup-chapter-headings',
    '--smarten-punctuation',
    '--sr1-search', r'^\s*\d+\s*$', '--sr1-replace', '',
]
LAYOUT_OPTS = [
    '--output-profile', 'kindle',
    '--margin-top', '5', '--margin-bottom', '5', '--margin-left', '5', '--margin-right', '5',
    # Used only when the book has no ToC of its own; cleanup makes chapters h2 and sections h3.
    '--level1-toc', '//h:h1|//h:h2', '--level2-toc', '//h:h3',
]
# Equivalent of --remove-paragraph-spacing (indent, no gap between paragraphs),
# written as CSS so contents entries, dedications and scene breaks can opt out.
# Calibre's own switch forces the indent onto every paragraph.
BOOK_CSS = (
    'p{margin-top:0 !important;margin-bottom:0 !important;text-indent:1.5em}'
    'h2{page-break-before:always;text-align:center;font-size:1.1em;letter-spacing:0.08em;'
    'margin:2.5em 0 2em;text-indent:0}'
    'h2 .ctitle{display:block;font-size:1.35em;letter-spacing:0;margin-top:0.4em}'
    'h3{font-weight:bold;font-size:1.05em;margin:1.6em 0 0.6em;text-indent:0;page-break-after:avoid}'
    'p.tocentry{text-indent:0;margin-bottom:0.45em !important}'
    'p.dedication{page-break-before:always;page-break-after:always;text-align:center;'
    'text-indent:0;margin-top:35% !important}'
    'p.scenebreak{text-indent:0;text-align:center;margin-top:0.8em !important;margin-bottom:0.8em !important}'
)
UNWRAP_FALLBACKS = [0.3, 0.2, 0.1]


def run(cmd, **kw):
    print('$', ' '.join(f'"{c}"' if ' ' in c else c for c in cmd[:6]), '...' if len(cmd) > 6 else '')
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print(r.stdout[-3000:], r.stderr[-3000:])
        sys.exit(f'Command failed: {cmd[0]}')
    return r


def safe_filename(s):
    s = re.sub(r'[^\w .-]', '', s, flags=re.UNICODE)
    return re.sub(r'\s+', ' ', s).strip()[:120] or 'book'


def paragraphs(epub_path):
    out = []
    with zipfile.ZipFile(epub_path) as z:
        for n in sorted(z.namelist()):
            if n.endswith(('.html', '.xhtml', '.htm')):
                t = z.read(n).decode('utf-8', 'replace')
                out += [re.sub(r'<[^>]+>', '', p).strip() for p in re.findall(r'<p[^>]*>(.*?)</p>', t, re.S)]
    return [p for p in out if p]


def line_split_ratio(epub_path):
    """Share of paragraphs that look like single PDF lines (end mid-sentence, next starts lowercase)."""
    ps = paragraphs(epub_path)
    if len(ps) < 20:
        return 0.0
    broken = sum(1 for a, b in zip(ps, ps[1:]) if a[-1:].isalpha() and b[:1].islower())
    return broken / len(ps)


def pdf_metadata(pdf):
    meta = {}
    try:
        info = subprocess.run(['pdfinfo', pdf], capture_output=True, text=True).stdout
        for line in info.splitlines():
            k, _, v = line.partition(':')
            meta[k.strip().lower()] = v.strip()
    except FileNotFoundError:
        pass
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pdf')
    ap.add_argument('--out-dir', default='.')
    ap.add_argument('--title')
    ap.add_argument('--author')
    ap.add_argument('--language', default='en')
    ap.add_argument('--publisher')
    ap.add_argument('--pubdate', help='YYYY-MM-DD')
    ap.add_argument('--isbn')
    ap.add_argument('--tags')
    ap.add_argument('--unwrap', type=float, default=0.45)
    ap.add_argument('--device', default='kindle10')
    ap.add_argument('--epub', action='store_true', help='also build an EPUB 2 copy (for Send to Kindle)')
    ap.add_argument('--no-preview', action='store_true')
    ap.add_argument('--no-cover', action='store_true', help='do not use page 1 of the PDF as the cover')
    a = ap.parse_args()

    out = os.path.abspath(a.out_dir)
    work = os.path.join(out, '_work')
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    pdf = os.path.join(work, 'input.pdf')
    shutil.copy(a.pdf, pdf)

    pm = pdf_metadata(pdf)
    title = a.title or pm.get('title') or os.path.splitext(os.path.basename(a.pdf))[0]
    title = re.sub(r'\s*-\s*PDFDrive\.com\s*$', '', title)
    author = a.author or pm.get('author') or 'Unknown'
    report = {'input': os.path.basename(a.pdf), 'pdf_pages': pm.get('pages'), 'title': title, 'author': author}

    if pm.get('pages') and int(pm['pages']) > 0:
        txt = subprocess.run(['pdftotext', '-l', '15', pdf, '-'], capture_output=True, text=True).stdout
        if len(txt.strip()) < 200:
            report['warning'] = ('The first pages have almost no text layer: this looks like a scanned PDF. '
                                 'Conversion will give page images, not reflowable text. Run OCR first.')
            print('WARNING:', report['warning'])

    # 1. PDF -> staging EPUB, retrying the unwrap factor if lines were not joined
    stage = os.path.join(work, 'stage.epub')
    tried = []
    for factor in [a.unwrap] + [f for f in UNWRAP_FALLBACKS if f < a.unwrap]:
        run(['ebook-convert', pdf, stage, '--unwrap-factor', str(factor)] + TEXT_OPTS)
        ratio = line_split_ratio(stage)
        tried.append({'unwrap_factor': factor, 'line_split_ratio': round(ratio, 3)})
        print(f'  unwrap {factor}: {ratio:.1%} of paragraphs look like broken lines')
        if ratio < 0.15:
            break
    report['unwrap_attempts'] = tried
    report['unwrap_factor_used'] = tried[-1]['unwrap_factor']

    # 2. Cleanup
    sdir = os.path.join(work, 'stage')
    with zipfile.ZipFile(stage) as z:
        z.extractall(sdir)
    r = run([sys.executable, os.path.join(HERE, 'cleanup_epub.py'), sdir, '--language', a.language])
    report['cleanup'] = json.loads(r.stdout.strip().splitlines()[-1])
    fixed = os.path.join(work, 'fixed.epub')
    with zipfile.ZipFile(fixed, 'w') as z:
        z.write(os.path.join(sdir, 'mimetype'), 'mimetype', compress_type=zipfile.ZIP_STORED)
        for root, _, files in os.walk(sdir):
            for fn in files:
                p = os.path.join(root, fn)
                rel = os.path.relpath(p, sdir)
                if rel != 'mimetype':
                    z.write(p, rel, compress_type=zipfile.ZIP_DEFLATED)

    # 3. Build the books
    meta = ['--title', title, '--authors', author, '--language', a.language]
    if ' ' in author.strip():
        parts = author.strip().split()
        meta += ['--author-sort', f'{parts[-1]}, {" ".join(parts[:-1])}']
    if a.publisher:
        meta += ['--publisher', a.publisher]
    if a.pubdate:
        meta += ['--pubdate', a.pubdate + 'T12:00:00+00:00']
    if a.isbn:
        meta += ['--isbn', a.isbn]
    if a.tags:
        meta += ['--tags', a.tags]
    if not a.no_cover:
        cover = os.path.join(work, 'cover')
        subprocess.run(['pdftoppm', '-f', '1', '-l', '1', '-r', '120', '-jpeg', '-singlefile', pdf, cover])
        if os.path.exists(cover + '.jpg'):
            meta += ['--cover', cover + '.jpg']

    # No usable contents in the PDF: build one from the chapter (h2) and section (h3) headings
    ncx = ''.join(open(os.path.join(r, f), encoding='utf-8', errors='replace').read()
                  for r, _, fs in os.walk(sdir) for f in fs if f.endswith('.ncx'))
    toc_opts = ['--use-auto-toc'] if ncx.count('<navPoint') < 2 else []
    report['toc_source'] = 'built from headings' if toc_opts else "the PDF's own"

    short = title.split(':')[0].strip()
    base = safe_filename(f'{short} - {author}')
    azw3 = os.path.join(out, base + '.azw3')
    run(['ebook-convert', fixed, azw3] + LAYOUT_OPTS + toc_opts + ['--extra-css', BOOK_CSS] + meta)
    report['azw3'] = azw3
    if a.epub:
        epub = os.path.join(out, base + '.epub')
        # EPUB 2: calibre 7.x can crash upgrading this content to EPUB 3, and Send to Kindle accepts EPUB 2.
        run(['ebook-convert', fixed, epub, '--epub-version', '2', '--extra-css', BOOK_CSS]
            + toc_opts + ['--level1-toc', '//h:h1|//h:h2', '--level2-toc', '//h:h3'] + meta)
        report['epub'] = epub

    # 4. Validate
    vcmd = [sys.executable, os.path.join(HERE, 'validate.py'), azw3]
    if report.get('epub'):
        vcmd.append(report['epub'])
    r = subprocess.run(vcmd, capture_output=True, text=True)
    print(r.stdout)
    report['validation'] = json.loads(r.stdout.strip().splitlines()[-1])

    # 5. Preview
    if not a.no_preview:
        sheet = os.path.join(out, safe_filename(f'Kindle Preview - {short}') + '.png')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'preview.py'), azw3, sheet, '--device', a.device],
                           capture_output=True, text=True)
        print(r.stdout[-2000:], r.stderr[-2000:])
        if os.path.exists(sheet):
            report['preview'] = sheet
            report['preview_pages'] = os.path.join(out, '_work', 'preview_pages')

    with open(os.path.join(out, 'report.json'), 'w') as f:
        json.dump(report, f, indent=2)
    print('\nREPORT', json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
