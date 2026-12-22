#!/usr/bin/env python3
"""Structural checks on a finished book, opened back up as an EPUB.

  python3 check_structure.py roundtrip.epub [--expect-top N] [--json]

validate.py runs this on the EPUB that calibre makes from the AZW3, so it sees
what the Kindle file actually contains. Checks:
  FAIL  every contents (NCX) entry lands exactly on a heading whose normalised
        text matches its label
  FAIL  every chapter heading contains its title when the entry label has one
  FAIL  no generated "Document Outline" or inline contents page after the text
  WARN  no screen holding only a chapter label or only a title
  WARN  top-level contents entries == the PDF outline's top-level entries (+ added units)
  INFO  words in front, main and back matter, and the back-matter share
Prints one line per check, then one JSON line.
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from booklib import HEADINGS, Book, classify, clean_space, is_label, norm, split_label, words  # noqa: E402

OK, WARN, FAIL, INFO = 'ok', 'warn', 'fail', 'info'


def heading_for(el):
    """The heading an NCX target lands on: the element itself, its heading parent, or the
    heading right after an empty anchor."""
    if el is None:
        return None
    if el.name in HEADINGS:
        return el
    p = el.find_parent(HEADINGS)
    if p is not None:
        return p
    if not clean_space(el.get_text()):
        nxt = el.find_next(lambda t: getattr(t, 'name', None) is not None and (
            t.name in HEADINGS or (t.name in ('p', 'div') and clean_space(t.get_text()))))
        if nxt is not None and nxt.name in HEADINGS:
            return nxt
        # an anchor at the start of a block whose first child is the heading
        for ch in el.parent.children if el.parent is not None else []:
            if getattr(ch, 'name', None) in HEADINGS:
                return ch
    return None


def label_keys(label):
    lab, title = split_label(label)
    ks = {norm(label), norm(lab or ''), norm(title or ''), norm(lab or '') + norm(title or '')}
    return {k for k in ks if k}


def check(folder, expect_top=None):
    book = Book(folder)
    results = []
    ncx_dir = os.path.dirname(book.ncx_href or '')
    misses, untitled = [], []
    landed = []
    for p in book.toc_points():
        path, _, frag = p.src.partition('#')
        href = os.path.normpath(os.path.join(ncx_dir, path)).replace(os.sep, '/') if path else None
        doc = book.doc_by_href.get(href)
        el = doc.soup.find(id=frag) if doc is not None and frag else None
        if doc is not None and not frag:
            el = doc.body.find(HEADINGS) if doc.body else None
            first_text = next((b for b in doc.blocks() if clean_space(b.get_text())), None)
            if el is not None and first_text is not el:
                el = None
        h = heading_for(el)
        if h is None:
            misses.append(f'{p.label!r} -> {p.src} (not a heading)')
            continue
        ht = norm(h.get_text())
        keys = label_keys(p.label)
        if ht not in keys:
            misses.append(f'{p.label!r} -> heading {clean_space(h.get_text())[:60]!r}')
            continue
        landed.append((p, h))
        lab, title = split_label(p.label)
        if title and norm(title) not in ht:
            untitled.append(f'{p.label!r}: heading is {clean_space(h.get_text())[:60]!r}')
    n = len(book.toc_points())
    results.append(('Contents entries land on their headings', FAIL if misses or not n else OK,
                    (f'{n - len(misses)}/{n} entries on their heading' if n else 'no contents entries') +
                    ('; misses: ' + '; '.join(misses[:8]) if misses else '')))
    results.append(('Chapter headings carry their titles', FAIL if untitled else OK,
                    '; '.join(untitled[:8]) if untitled else f'{len(landed)} headings checked'))

    start_idx = None
    refs = book._x('//opf:guide/opf:reference[@type="text"]/@href')
    if refs:
        start_idx = next((k for k, d in enumerate(book.docs) if d.href == refs[0].split('#')[0]), None)

    # screens holding only a label or only a title, from the start of the text on (a title
    # page or a dedication standing alone before it is intended)
    lone = []
    for k, d in enumerate(book.docs):
        if book.is_cover_doc(d) or d.body is None or (start_idx is not None and k < start_idx):
            continue
        blocks = [b for b in d.blocks() if clean_space(b.get_text()) or b.find(['img', 'svg'])]
        if not blocks or any(b.find(['img', 'svg']) for b in blocks):
            continue
        heads = [b for b in blocks if b.name in HEADINGS]
        rest = [b for b in blocks if b.name not in HEADINGS]
        rest_words = sum(words(b.get_text(' ')) for b in rest)
        if heads and all(h.name == 'h1' for h in heads):
            continue   # a Part opener page is meant to stand alone
        if heads and rest_words < 3 and not any(b.find('a', href=True) for b in rest):
            lone.append(f'{d.href}: only {clean_space(heads[0].get_text())[:50]!r}')
        elif not heads and len(rest) == 1 and is_label(rest[0].get_text(), allow_bare_number=True):
            lone.append(f'{d.href}: only {clean_space(rest[0].get_text())[:50]!r}')
    results.append(('No screen holding only a label or title', WARN if lone else OK,
                    '; '.join(lone[:6]) if lone else 'none'))

    # generated pages: a page of links after the start of the text that no contents entry
    # points to (calibre's inline "Table of Contents", PDF input's "Document Outline")
    targeted = set()
    for p in book.toc_points():
        path = p.src.partition('#')[0]
        if path:
            targeted.add(os.path.normpath(os.path.join(ncx_dir, path)).replace(os.sep, '/'))
    gen = []
    for k, d in enumerate(book.docs):
        if d.body is None:
            continue
        for h in d.body.find_all(HEADINGS):
            if norm(h.get_text()) == 'documentoutline':
                gen.append(f'{d.href}: "Document Outline"')
        text = clean_space(d.body.get_text())
        link_text = clean_space(' '.join(a.get_text() for a in d.body.find_all('a', href=True)))
        head_text = clean_space(' '.join(h.get_text() for h in d.body.find_all(HEADINGS)))
        after_start = start_idx is not None and k > start_idx or start_idx is None and k >= len(book.docs) - 2
        if after_start and d.href not in targeted and len(d.body.find_all('a', href=True)) >= 3 and \
                len(link_text) + len(head_text) >= 0.9 * len(text):
            gen.append(f'{d.href}: a page of links after the text ({head_text[:40]!r})')
    results.append(('No generated outline or inline contents page', FAIL if gen else OK,
                    '; '.join(gen) if gen else 'none'))

    if expect_top is not None:
        top = len(book.toc)
        results.append(('Chapter count matches the outline', OK if top == expect_top else WARN,
                        f'{top} top-level entries, outline has {expect_top}'))

    # matter
    counts = {'front': 0, 'main': 0, 'back': 0}
    cur = 'front'   # anything before the first chapter-level heading
    for d in book.docs:
        if book.is_cover_doc(d):
            continue
        for b in d.blocks():
            if b.name in ('h1', 'h2'):
                cur = classify(clean_space(' '.join(s.get_text() for s in b.find_all('span')) or b.get_text()))
            counts[cur] += words(b.get_text(' '))
    total = counts['main'] + counts['back']
    share = counts['back'] / total if total else 0.0
    results.append(('Words: main text and back matter', INFO,
                    f"front {counts['front']}, main {counts['main']}, back {counts['back']} "
                    f"(back matter is {share:.0%} of what follows the start)"))
    return results, counts, share


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('epub')
    ap.add_argument('--expect-top', type=int)
    a = ap.parse_args()
    tmp = tempfile.mkdtemp()
    try:
        if os.path.isdir(a.epub):
            folder = a.epub
        else:
            with zipfile.ZipFile(a.epub) as z:
                z.extractall(tmp)
            folder = tmp
        results, counts, share = check(folder, a.expect_top)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    mark = {OK: 'PASS', WARN: 'WARN', FAIL: 'FAIL', INFO: 'INFO'}
    for name, st, detail in results:
        print(f'[{mark[st]}] {name}: {detail}')
    print(json.dumps({'checks': [{'check': n, 'status': s, 'detail': d} for n, s, d in results],
                      'words': counts, 'back_matter_share': round(share, 3)}))


if __name__ == '__main__':
    main()
