#!/usr/bin/env python3
"""Structural checks on a finished book, opened back up as an EPUB.

  python3 check_structure.py roundtrip.epub [--expect-top N] [--pdf book.pdf]

validate.py runs this on the EPUB that calibre makes from the AZW3, so it sees
what the Kindle file actually contains. Checks:
  FAIL  every contents (NCX) entry lands exactly on a heading whose normalised
        text matches its label
  FAIL  every chapter heading contains its title when the entry label has one
  FAIL  no generated "Document Outline" or inline contents page after the text
  WARN  no screen holding only a chapter label or only a title
  WARN  top-level contents entries == the PDF outline's top-level entries (+ added units)
  WARN  front matter (everything before the start-reading point) is at most 5% of the words
  INFO  words in front, main and back matter, and the back-matter share
With --pdf, the book is also compared with the PDF it came from:
  WARN  a heading that is also a running head is one heading, is printed in the body of a
        page, and its running head is gone from the text
  WARN  every chapter label pdftotext finds ("Chapter 4") has a heading
Prints one line per check, then one JSON line.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from booklib import (HEADINGS, NUMBERED, Book, classify, clean_space, is_label, label_key, norm,  # noqa: E402
                     number_value, split_label, words)

OK, WARN, FAIL, INFO = 'ok', 'warn', 'fail', 'info'
MAX_FRONT = 0.05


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


def heading_texts(h):
    """A heading's whole text, label and title."""
    return [t for t in [clean_space(h.get_text(' '))] + [clean_space(s.get_text(' ')) for s in h.find_all('span')] if t]


def is_contents_line(el):
    links = clean_space(' '.join(a.get_text() for a in el.find_all('a', href=True)))
    return 'tocentry' in (el.get('class') or []) or bool(links) and links == clean_space(el.get_text())


def check_running_heads(book, layout):
    """Headings whose text the PDF also prints in page margins: is the book's heading the real
    one, and are the running heads gone? Chapter titles as running heads are normal, so a
    match alone is only reported."""
    name = 'Headings and running heads'
    margin, body, body_text = {}, set(), []
    for page, lines in layout.pages.items():
        for ln in lines:
            keys = {norm(ln.text), norm(re.sub(r'\d+', '', ln.text))} | {norm(p) for p in ln.parts}
            if ln.zone != 'body' and ln.size < 1.3 * (layout.body_size or 1):
                for k in keys:
                    if len(k) > 1:
                        margin.setdefault(k, []).append((page, ln))
            if not layout.is_furniture(ln):
                body_text.append((norm(ln.text), ln))
    for r in layout.runs:
        body.add(norm(r.text))
    body |= {k for k, ln in body_text if ln.zone == 'body'}
    blocks = [b for d in book.docs if not book.is_cover_doc(d) for b in d.blocks()
              if clean_space(b.get_text()) and not is_contents_line(b)]
    alone = [norm(b.get_text()) for b in blocks if b.name not in HEADINGS]
    pdf_all = ''.join(b for b, _ in body_text)
    everything = '|'.join(norm(b.get_text()) for b in blocks)
    heads = [h for h in blocks if h.name in HEADINGS]
    seen, matched, bad = set(), 0, []
    for h in heads:
        hit = None
        for t in heading_texts(h):
            k = norm(t)
            if k in margin and not re.fullmatch(r'\d+|[ivxlcdm]+', k):
                hit = (t, k)
        if hit is None or hit[1] in seen:
            continue
        t, k = hit
        seen.add(k)
        n_heads = sum(k in {norm(x) for x in heading_texts(o)} for o in heads)
        shown = sum(k == b for b, _ in body_text)
        others = [ln for _, ln in margin[k] if layout.is_furniture(ln)]
        if not others and shown <= 1:
            continue        # the opener itself, printed high on its page
        matched += 1
        if k not in body and not any(norm(x) in body for x in heading_texts(h)):
            bad.append(f'{t[:50]!r} is only printed in page margins')
        elif n_heads > max(1, shown):
            bad.append(f'{t[:50]!r} is a heading {n_heads} times')
        else:
            stay = sum(a == k for a in alone) - max(0, shown - n_heads)
            if len(k) >= 8:
                # inside paragraphs too: more often in the book than the PDF prints it in its text
                in_pdf = max(1, pdf_all.count(k))
                stay = max(stay, everything.count(k) - in_pdf)
            if stay > 0:
                bad.append(f'running head {t[:50]!r} is still in the text ({stay}x)')
    if bad:
        return name, WARN, '; '.join(bad[:6])
    return name, INFO if matched else OK, (f'{matched} headings are also running heads; the running heads are gone '
                                           'from the text' if matched else 'no heading is also a running head')


_PDF_LABEL = re.compile(rf'^(?P<label>{NUMBERED})\s*(?:[.:]?$|[:.\-–—]\s*(?-i:[^\W\d_a-z]).{{0,100}}$)', re.I)


def pdf_labels(text):
    """Distinct numbered labels ('Chapter 4', 'PART ONE') that stand on a line of their own in
    pdftotext's output, contents pages left out. {key: label as printed}"""
    out = {}
    for page in text.split('\f'):
        lines = [clean_space(x) for x in page.splitlines()]
        found = {}
        for i, line in enumerate(lines):
            m = _PDF_LABEL.match(line)
            # the last line of 'It is all in / Chapter 4.' is not a label: what comes before one is complete
            if m and line[:1].isupper() and (i == 0 or not lines[i - 1] or lines[i - 1].isdigit() or
                                             lines[i - 1].endswith(('.', '!', '?', '”', '"', '’'))):
                found.setdefault(label_key(m.group('label')), m.group('label'))
        if len(found) < 3 and not any(norm(x) in ('contents', 'tableofcontents') for x in lines):
            for k, v in found.items():
                out.setdefault(k, v)
    out.pop('', None)
    # 'Section 2' numbers part of a chapter, unless it is the only kind of label in the book
    chapters = {k: v for k, v in out.items() if not k.startswith('section#')}
    return chapters or out


def check_labels(book, text):
    name = 'Chapter labels in the PDF have headings'
    want = pdf_labels(text)
    if not want:
        return name, INFO, 'the PDF prints no numbered labels such as "Chapter 1"'
    have, numbers = set(), set()
    for d in book.docs:
        for h in (d.body.find_all(HEADINGS) if d.body else []):
            for t in heading_texts(h):
                m = re.match(rf'^{NUMBERED}\b', t, re.I)
                have.add(label_key(m.group(0)) if m else '')
                numbers.add(number_value(t))
    # a running head 'Chapter 4' over a chapter headed just '4' is the same chapter
    missing = [v for k, v in want.items() if k not in have and int(k.partition('#')[2]) not in numbers]
    n = len(want)
    return name, WARN if missing else OK, f'{n - len(missing)} of {n} labels found by pdftotext have a heading' + (
        '; missing: ' + ', '.join(missing[:10]) if missing else '')


def check_against_pdf(book, pdf):
    try:
        from pdflayout import Layout
        layout = Layout(pdf, title=book.title())
        text = subprocess.run(['pdftotext', pdf, '-'], capture_output=True).stdout.decode('utf-8', 'replace')
    except OSError as e:
        return [('Comparison with the PDF', INFO, f'skipped, poppler is not available ({e})')]
    return [check_running_heads(book, layout), check_labels(book, text)]


def check(folder, expect_top=None, pdf=None):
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

    if pdf:
        results += check_against_pdf(book, pdf)

    # matter
    before = sum(words(b.get_text(' ')) for d in book.docs[:start_idx or 0] if not book.is_cover_doc(d)
                 for b in d.blocks())
    everything = sum(words(b.get_text(' ')) for d in book.docs if not book.is_cover_doc(d) for b in d.blocks())
    front_share = before / everything if everything else 0.0
    results.append((f'Front matter is at most {MAX_FRONT:.0%} of the words', WARN if front_share > MAX_FRONT else OK,
                    f'{before} of {everything} words ({front_share:.1%}) come before the start' + (
                        ': check that no chapter is among them' if front_share > MAX_FRONT else '')))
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
    ap.add_argument('--pdf', help='the PDF the book was made from')
    a = ap.parse_args()
    tmp = tempfile.mkdtemp()
    try:
        if os.path.isdir(a.epub):
            folder = a.epub
        else:
            with zipfile.ZipFile(a.epub) as z:
                z.extractall(tmp)
            folder = tmp
        results, counts, share = check(folder, a.expect_top, a.pdf)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    mark = {OK: 'PASS', WARN: 'WARN', FAIL: 'FAIL', INFO: 'INFO'}
    for name, st, detail in results:
        print(f'[{mark[st]}] {name}: {detail}')
    print(json.dumps({'checks': [{'check': n, 'status': s, 'detail': d} for n, s, d in results],
                      'words': counts, 'back_matter_share': round(share, 3)}))


if __name__ == '__main__':
    main()
