#!/usr/bin/env python3
"""PDF -> Kindle AZW3, validated and previewed (EPUB copy optional with --epub).

Pipeline
  1. PDF -> staging EPUB with the text options of the house command
     (heuristics, unwrap factor, smart punctuation, page-number removal).
     If the unwrap factor leaves the text as one paragraph per PDF line,
     retry with a lower factor.
  2. cleanup_epub.py repairs what PDFs leave behind (page numbers, paragraphs
     split at page breaks, repeated words, figures dropped mid-sentence, glued
     headings) and builds the structure: chapters, Parts and sections from the
     PDF outline or its typography, one h2 per chapter opener, contents entries
     that point at their headings, front/main/back matter, start reading.
  3. Staging EPUB -> AZW3 with the layout options of the house command
     (kindle output profile, 5pt margins), keeping the cleanup's own contents.
  4. validate.py checks the file, including its structure (check_structure.py).
  5. preview.py renders sample screens, every chapter opener and some contents jumps.

Usage
  python3 pdf2azw3.py book.pdf --out-dir out/ [--title T] [--author A]
      [--language en] [--unwrap 0.45] [--device kindle10] [--epub]
      [--isbn N] [--publisher P] [--pubdate YYYY-MM-DD] [--tags "a,b"]
      [--toc-depth chapters|sections]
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
sys.path.insert(0, HERE)

# The house command, split into the part that acts on the PDF text and the
# part that acts on the finished book.
TEXT_OPTS = [
    '--enable-heuristics',
    # Calibre's chapter guessing turns contents lines into chapter headings and
    # splits the book there; cleanup_epub.py detects chapters more reliably.
    '--disable-markup-chapter-headings',
    '--smarten-punctuation',
    # The house command's --sr1-search "^\s*\d+\s*$" (drop number-only lines) is left
    # out: it would also delete number-only chapter headings, and in calibre 7 it never
    # matches calibre's own markup. cleanup_epub.py removes page numbers instead, using
    # the PDF layout to remove only numbers the PDF prints in a page margin.
]
LAYOUT_OPTS = [
    '--output-profile', 'kindle',
    '--margin-top', '5', '--margin-bottom', '5', '--margin-left', '5', '--margin-right', '5',
    # cleanup_epub.py writes the contents (NCX) itself, every entry on its heading.
    # These keep calibre from adding to it or replacing it.
    '--no-chapters-in-toc', '--max-toc-links', '0', '--toc-threshold', '0',
    # calibre appends an inline "Table of Contents" page at the end of AZW3 books.
    # It would count as text still to read in "time left in book".
    '--no-inline-toc',
]
# Equivalent of --remove-paragraph-spacing (indent, no gap between paragraphs),
# written as CSS so contents entries, dedications and scene breaks can opt out.
# Calibre's own switch forces the indent onto every paragraph.
BOOK_CSS = (
    'p{margin-top:0 !important;margin-bottom:0 !important;text-indent:1.5em}'
    'h1{page-break-before:always;text-align:center;font-size:1.2em;letter-spacing:0.1em;'
    'margin:30% 0 1em;text-indent:0}'
    'h1 .ctitle{display:block;font-size:1.3em;letter-spacing:0;margin-top:0.5em}'
    'h2{page-break-before:always;text-align:center;font-size:1.1em;letter-spacing:0.08em;'
    'margin:2.5em 0 2em;text-indent:0;page-break-after:avoid}'
    'h1 .clabel,h2 .clabel{display:block}'
    'h2 .ctitle{display:block;font-size:1.35em;letter-spacing:0;margin-top:0.4em}'
    'h2 .csub{display:block;font-size:1em;font-style:italic;letter-spacing:0;margin-top:0.4em}'
    'h3,h4{font-weight:bold;font-size:1.05em;margin:1.6em 0 0.6em;text-indent:0;'
    'page-break-before:auto;page-break-after:avoid}'
    'h4{font-size:1em}'
    'p.tocentry{text-indent:0;margin-bottom:0.45em !important}'
    'p.tocsection{margin-left:1.5em}'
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


def spine_files(z):
    """The EPUB's HTML files in spine (reading) order."""
    names = z.namelist()
    try:
        cont = z.read('META-INF/container.xml').decode('utf-8', 'replace')
        opf_name = re.search(r'full-path="([^"]+)"', cont).group(1)
        opf = z.read(opf_name).decode('utf-8', 'replace')
        base = os.path.dirname(opf_name)
        hrefs = {m.group(1): m.group(2) for m in
                 re.finditer(r'<item\b[^>]*?id="([^"]+)"[^>]*?href="([^"]+)"', opf)}
        hrefs.update({m.group(2): m.group(1) for m in
                      re.finditer(r'<item\b[^>]*?href="([^"]+)"[^>]*?id="([^"]+)"', opf)})
        order = [hrefs.get(i) for i in re.findall(r'<itemref\b[^>]*idref="([^"]+)"', opf)]
        files = [os.path.normpath(os.path.join(base, h)).replace(os.sep, '/') for h in order if h]
        return [f for f in files if f in names]
    except (KeyError, AttributeError):
        return sorted(n for n in names if n.endswith(('.html', '.xhtml', '.htm')))


def paragraphs(epub_path):
    out = []
    with zipfile.ZipFile(epub_path) as z:
        for n in spine_files(z):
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
    ap.add_argument('--toc-depth', choices=['chapters', 'sections'], default='chapters',
                    help='contents (NCX) depth. chapters: Kindle counts "time left in chapter" to the next '
                         'chapter (sections stay reachable from the contents page). sections: sections are '
                         'in the Go To menu, but each one ends the chapter countdown. See SKILL.md.')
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
    r = run([sys.executable, os.path.join(HERE, 'cleanup_epub.py'), sdir, '--language', a.language,
             '--pdf', pdf, '--title', title, '--toc-depth', a.toc_depth])
    cleanup = json.loads(r.stdout.strip().splitlines()[-1])
    headings = cleanup.pop('headings', [])
    keys = ['toc_source', 'toc_depth', 'parts', 'chapters', 'sections', 'outline_entries', 'outline_top',
            'unmatched_toc', 'toc_lines_linked', 'toc_lines_unmatched', 'contents_page_generated',
            'expected_top', 'start_reading', 'words', 'back_matter_share', 'generated_pages_removed',
            'outline_rejected', 'chapters_added']
    report['structure'] = {k: cleanup.pop(k) for k in keys if k in cleanup}
    report['structure'].setdefault('unmatched_toc', [])
    report['structure']['generated_pages_removed'] = report['structure'].get('generated_pages_removed', 0)
    report['cleanup'] = cleanup
    with open(os.path.join(work, 'headings.json'), 'w', encoding='utf-8') as f:
        json.dump(headings, f, indent=1)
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

    # The cleanup wrote the contents: from the PDF outline when it has one, otherwise
    # from the detected headings. Either way every entry points at its heading.
    report['toc_source'] = {'outline': "the PDF's outline, retargeted to the headings",
                            'detected': 'built from the detected headings'}.get(
        report['structure'].get('toc_source'), 'unknown')

    short = title.split(':')[0].strip()
    base = safe_filename(f'{short} - {author}')
    azw3 = os.path.join(out, base + '.azw3')
    run(['ebook-convert', fixed, azw3] + LAYOUT_OPTS + ['--extra-css', BOOK_CSS] + meta)
    report['azw3'] = azw3
    if a.epub:
        epub = os.path.join(out, base + '.epub')
        # EPUB 2: calibre 7.x can crash upgrading this content to EPUB 3, and Send to Kindle accepts EPUB 2.
        run(['ebook-convert', fixed, epub, '--epub-version', '2', '--extra-css', BOOK_CSS,
             '--no-chapters-in-toc', '--max-toc-links', '0', '--toc-threshold', '0',
             ] + meta)
        report['epub'] = epub

    # 4. Validate
    vcmd = [sys.executable, os.path.join(HERE, 'validate.py'), azw3, '--pdf', pdf]
    if report.get('epub'):
        vcmd.insert(3, report['epub'])
    if report['structure'].get('expected_top'):
        vcmd += ['--expect-top', str(report['structure']['expected_top'])]
    r = subprocess.run(vcmd, capture_output=True, text=True)
    print(r.stdout)
    report['validation'] = json.loads(r.stdout.strip().splitlines()[-1])

    # 5. Preview
    if not a.no_preview:
        sheet = os.path.join(out, safe_filename(f'Kindle Preview - {short}') + '.png')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'preview.py'), azw3, sheet, '--device', a.device,
                            '--headings', os.path.join(work, 'headings.json')],
                           capture_output=True, text=True)
        print(r.stdout[-2000:], r.stderr[-2000:])
        if os.path.exists(sheet):
            report['preview'] = sheet
            report['preview_pages'] = os.path.join(out, '_work', 'preview_pages')
        try:
            pv = json.loads(r.stdout.strip().splitlines()[-1])
            report['preview_chapters'] = pv.get('chapters_sheet')
            report['lone_heading_screens'] = pv.get('lone_heading_screens', [])
            if pv.get('lone_heading_screens'):
                report['validation']['checks'].append({
                    'check': 'Screens holding only a heading', 'status': 'warn',
                    'detail': '; '.join(pv['lone_heading_screens'][:5])})
                if report['validation']['overall'] == 'ok':
                    report['validation']['overall'] = 'warn'
        except (ValueError, IndexError):
            pass

    with open(os.path.join(out, 'report.json'), 'w') as f:
        json.dump(report, f, indent=2)
    print('\nREPORT', json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
