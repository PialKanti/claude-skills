#!/usr/bin/env python3
"""Validate a Kindle AZW3 (and optionally an EPUB) before it goes on a device.

  python3 validate.py book.azw3 [book.epub] [--expect-top N] [--pdf book.pdf]

AZW3 checks (from calibre's MOBI inspector):
  KF8 format (file version 8), no DRM/encryption, CDE type EBOK (shows under
  Books), title, author, language, embedded cover + thumbnail, table of
  contents, start-reading location (EXTH 116), image count/size, file size.
Content check: the AZW3 is opened back into an EPUB and run through calibre's
  book checker (broken links, bad markup, loose text, missing files).
Structure check (check_structure.py, on the same EPUB): contents entries on
  their headings, chapter titles, lone label/title screens, generated pages,
  chapter count, front-matter share, and the words in front, main and back matter.
  With --pdf also: running heads left in the text or taken for headings, and chapter
  labels the PDF prints that have no heading.
EPUB check: EPUBCheck, the standard validator (what Send to Kindle expects).

Prints a human summary, then one JSON line with the results.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ENV = dict(os.environ, QT_QPA_PLATFORM='offscreen', QTWEBENGINE_CHROMIUM_FLAGS='--no-sandbox')
OK, WARN, FAIL, INFO = 'ok', 'warn', 'fail', 'info'


def check_azw3(path):
    res = []
    tmp = tempfile.mkdtemp()
    book = os.path.join(tmp, 'book.azw3')
    shutil.copy(path, book)
    subprocess.run(['calibre-debug', '--inspect-mobi', book], cwd=tmp, capture_output=True, env=ENV)
    hdrs = glob.glob(os.path.join(tmp, 'decompiled_*', 'header.txt'))
    if not hdrs:
        return [('Opens as a Kindle file', FAIL, 'calibre could not read the file')], tmp
    h = open(hdrs[0], encoding='utf-8', errors='replace').read()
    get = lambda pat: (re.search(pat, h, re.M) or [None, None])[1]

    ver = get(r'^File version: (\d+)')
    res.append(('Format', OK if ver == '8' else WARN,
                'KF8 / AZW3 (file version 8)' if ver == '8' else f'file version {ver} (old MOBI format)'))
    enc = get(r'^Encryption: (.+)$')
    res.append(('DRM / encryption', OK if enc and 'No encryption' in enc else FAIL, enc or 'unknown'))
    cde = get(r"CDE Type \(501\): b'(\w+)'")
    res.append(('Book type', OK if cde == 'EBOK' else WARN,
                {'EBOK': 'EBOK, listed under Books', 'PDOC': 'PDOC, listed under Docs'}.get(cde, str(cde))))
    title = get(r'Updated Title \(503\): b?["\'](.+)["\']$')
    res.append(('Title', OK if title else FAIL, title or 'missing'))
    author = get(r"Creator \(100\): b?[\"'](.+)[\"']$")
    res.append(('Author', OK if author and author != 'Unknown' else WARN, author or 'missing'))
    lang = get(r"Language \(524\): b'([\w-]+)'")
    res.append(('Language', OK if lang else WARN, lang or 'missing'))
    cover = get(r'CoverOffset \(201\): (\d+)')
    thumb = get(r'ThumbOffset \(202\): (\d+)')
    res.append(('Cover', OK if cover and thumb else WARN,
                'cover and library thumbnail embedded' if cover and thumb else 'no embedded cover'))
    ncx = get(r'^NCX index: (.+)$')
    res.append(('Table of contents', OK if ncx and 'NULL' not in ncx else WARN,
                'present' if ncx and 'NULL' not in ncx else 'missing'))
    start = get(r'StartOffset \(116\): (\d+)')
    res.append(('Start reading location', OK if start else WARN,
                f'set (EXTH 116, offset {start})' if start else 'not set: the book opens at the cover'))
    imgs = glob.glob(os.path.join(tmp, 'decompiled_*', 'images', '*'))
    big = [i for i in imgs if os.path.getsize(i) > 5 * 1024 * 1024]
    res.append(('Images', WARN if big else OK,
                f'{len(imgs)} images, largest {max([os.path.getsize(i) for i in imgs] or [0]) // 1024} KB'
                + (f'; {len(big)} over 5 MB' if big else '')))
    size = os.path.getsize(path)
    res.append(('File size', OK if size < 50 * 1024 * 1024 else WARN, f'{size / 1024 / 1024:.1f} MB'))
    return res, tmp


def check_content(path, tmp):
    rt = os.path.join(tmp, 'roundtrip.epub')
    subprocess.run(['ebook-convert', path, rt], capture_output=True, env=ENV)
    if not os.path.exists(rt):
        return ('Content check (calibre)', FAIL, 'could not open the book for checking')
    r = subprocess.run(['calibre-debug', os.path.join(HERE, 'check_book.py'), rt],
                       capture_output=True, text=True, env=ENV)
    try:
        data = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return ('Content check (calibre)', WARN, 'checker did not run: ' + r.stderr[-300:])
    errors = [e for e in data['items'] if e['level'] >= 3]
    # IDs calibre invents while opening an AZW3 back up are not in the AZW3 itself
    warns = [e for e in data['items'] if e['level'] == 2 and e['type'] != 'InvalidId']
    status = FAIL if errors else (WARN if warns else OK)
    detail = f"{len(errors)} errors, {len(warns)} warnings"
    if errors or warns:
        detail += ': ' + '; '.join(f"{e['type']} in {e['name']}: {e['msg'][:80]}" for e in (errors + warns)[:5])
    return ('Content check (calibre)', status, detail)


def check_structure(tmp, expect_top=None, pdf=None):
    rt = os.path.join(tmp, 'roundtrip.epub')
    if not os.path.exists(rt):
        return [('Structure check', FAIL, 'could not open the book for checking')], None
    cmd = [sys.executable, os.path.join(HERE, 'check_structure.py'), rt]
    if expect_top is not None:
        cmd += ['--expect-top', str(expect_top)]
    if pdf:
        cmd += ['--pdf', os.path.abspath(pdf)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        data = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return [('Structure check', FAIL, 'checker did not run: ' + r.stderr[-300:])], None
    return [(c['check'], c['status'], c['detail']) for c in data['checks']], data


def check_epub(path):
    jar = None
    try:
        import epubcheck as ec  # pip install epubcheck (bundles the Java tool)
        jar = os.path.join(os.path.dirname(ec.__file__), 'epubcheck.jar')
    except ImportError:
        pass
    if not jar or not os.path.exists(jar) or not shutil.which('java'):
        return ('EPUBCheck', WARN, 'not available (needs Java and `pip install epubcheck`)')
    r = subprocess.run(['java', '-jar', jar, path], capture_output=True, text=True)
    out = r.stdout + r.stderr
    m = re.search(r'Messages: (\d+) fatals / (\d+) errors / (\d+) warnings', out)
    if not m:
        return ('EPUBCheck', WARN, 'could not read result')
    f, e, w = map(int, m.groups())
    problems = [l for l in out.splitlines() if l.startswith(('FATAL', 'ERROR', 'WARNING'))]
    status = FAIL if f or e else (WARN if w else OK)
    return ('EPUBCheck', status, f'{f} fatal, {e} errors, {w} warnings' +
            ('; ' + ' | '.join(p[:120] for p in problems[:3]) if problems else ''))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('azw3')
    ap.add_argument('epub', nargs='?')
    ap.add_argument('--expect-top', type=int, help="top-level contents entries expected (from the PDF outline)")
    ap.add_argument('--pdf', help='the PDF it was made from, to compare chapters and running heads')
    a = ap.parse_args()
    results, tmp = check_azw3(a.azw3)
    results.append(check_content(a.azw3, tmp))
    structure, data = check_structure(tmp, a.expect_top, a.pdf)
    results += structure
    if a.epub:
        results.append(check_epub(a.epub))
    shutil.rmtree(tmp, ignore_errors=True)
    mark = {OK: 'PASS', WARN: 'WARN', FAIL: 'FAIL', INFO: 'INFO'}
    for name, st, detail in results:
        print(f'[{mark[st]}] {name}: {detail}')
    overall = FAIL if any(s == FAIL for _, s, _ in results) else WARN if any(s == WARN for _, s, _ in results) else OK
    out = {'overall': overall, 'checks': [{'check': n, 'status': s, 'detail': d} for n, s, d in results]}
    if data:
        out['words'] = data['words']
        out['back_matter_share'] = data['back_matter_share']
    print(json.dumps(out))


if __name__ == '__main__':
    main()
