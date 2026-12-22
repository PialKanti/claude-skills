"""Repair what a PDF leaves behind in a calibre-converted EPUB (unzipped folder),
and give it a correct structure.

  python3 cleanup_epub.py <unzipped-epub-dir> [--pdf input.pdf] [--title T] [--language en]
                          [--toc-depth chapters|sections]

The book is handled as one sequence of blocks in spine order, across the files
calibre split it into. In order:
  - removes calibre's generated "Document Outline" page
  - removes page numbers and running heads (those the PDF prints in its margins)
  - splits headings glued to the following text
  - joins paragraphs split where a PDF page or a calibre file ended, dropping
    words the PDF repeats across the break, moving figures that landed mid-sentence
  - finds chapters, Parts and sections (structure.py): from the PDF outline when it
    has one, otherwise from the PDF's typography and chapter labels
  - turns each chapter opener (label + title + subtitle) into one h2, sections into h3
  - links the printed contents page to the headings
  - classifies front, main and back matter; sets the start-reading location
  - rewrites the body as one file per chapter, and writes the NCX so that every
    entry points at its heading
Prints one JSON line of counts and structure facts (read by pdf2azw3.py).
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bs4 import BeautifulSoup, NavigableString  # noqa: E402

import structure  # noqa: E402
from booklib import Book, clean_space  # noqa: E402

END = tuple('.?!:;”"’)…—')
# "accountability, 129, 135–37": index lines end in page numbers and are never joined
INDEX_LINE = re.compile(r',\s*\d[\d–-]*\s*n?$')


def words(s):
    return s.split()


def overlap(a, b, max_k=40):
    aw, bw = words(a), words(b)
    for k in range(min(max_k, len(aw), len(bw)), 1, -1):
        if aw[-k:] == bw[:k]:
            return k
    return 0


def drop_leading_words(tag, k):
    """Remove the first k words of text inside tag, keeping markup."""
    for node in list(tag.descendants):
        if k <= 0:
            break
        if isinstance(node, NavigableString) and node.strip():
            toks = re.split(r'(\s+)', str(node).lstrip())
            out, n = [], 0
            for t in toks:
                if t.strip() and n < k:
                    n += 1
                    continue
                out.append(t)
            k -= n
            node.replace_with(''.join(out).lstrip())


def drop_repeats_inside(p):
    """An immediately repeated run of 6+ words inside one paragraph."""
    w = words(p.get_text())
    for size in range(min(30, len(w) // 2), 5, -1):
        for i in range(len(w) - 2 * size + 1):
            if w[i:i + size] == w[i + size:i + 2 * size]:
                return ' '.join(w[i:i + size])
    return None


def merge_page_breaks(book, display, stats):
    """Join paragraphs split at a page break or a calibre file split. Works on the
    whole spine-ordered sequence, so the two halves may be in different files."""
    seq = structure.Seq(book)
    # an anchor left loose between two blocks doesn't separate them
    ps = [e for e in seq.els if not structure.is_figure(e) and (e.name != 'a' or clean_space(e.get_text()))]
    figs_between = {}
    last = None
    for e in seq.els:
        if structure.is_figure(e):
            if last is not None:
                figs_between[id(last)] = figs_between.get(id(last), 0) + 1
        else:
            last = e
    i = 0
    while i < len(ps) - 1:
        a, b = ps[i], ps[i + 1]
        if a.name != 'p' or b.name != 'p' or id(a) in display or id(b) in display:
            i += 1
            continue
        at, bt = clean_space(a.get_text()), clean_space(b.get_text())
        k = overlap(at, bt) if at and bt else 0
        continues = bt[:1].islower() or k >= 2 or (bt[:1] in '“‘"\'(' and len(at) > 100)
        if len(at) > 30 and bt and not at.endswith(END) and continues and not INDEX_LINE.search(at) \
                and not b.find('a', href=True) and not a.find('a', href=True):
            if k:
                drop_leading_words(b, k)
                stats['overlap_removed'] = stats.get('overlap_removed', 0) + 1
            if not at.endswith('-'):
                a.append(' ')
            for child in list(b.contents):
                a.append(child.extract())
            b.decompose()
            ps.pop(i + 1)
            stats['merged'] = stats.get('merged', 0) + 1
            if figs_between.get(id(a)):
                stats['figures_moved_after_paragraph'] = stats.get('figures_moved_after_paragraph', 0) + \
                    figs_between.pop(id(a))
            continue  # the merged paragraph may continue onto the next page too
        i += 1


def small_repairs(book, stats, first_main=None):
    in_front = first_main is not None
    for d in book.docs:
        soup = d.soup
        for p in soup.find_all(['p', 'h1', 'h2']):
            if first_main is not None and p is first_main.el:
                in_front = False
            if p.name != 'p':
                continue
            # a paragraph that is just one link: a contents entry, no first-line indent
            links = p.find_all('a', href=True)
            t = clean_space(p.get_text())
            if len(links) == 1 and clean_space(links[0].get_text()) == t and t and 'tocentry' not in p.get('class', []):
                p['class'] = 'tocentry'
            # a dedication ("To …", italic, alone, before the text starts) gets its own page
            if in_front and re.match(r'^(To|For) ', t) and len(t) < 120 and p.find('i') and \
                    clean_space(p.find('i').get_text()) == t:
                p['class'] = 'dedication'
            rep = drop_repeats_inside(p)
            if rep:
                html = str(p)
                fixed = html.replace(rep + ' ' + rep, rep, 1)
                if fixed != html:
                    p.replace_with(BeautifulSoup(fixed, 'lxml').p)
                    stats['inner_repeats'] = stats.get('inner_repeats', 0) + 1
        if soup.body:
            for n in list(soup.body.children):
                if isinstance(n, NavigableString) and n.strip():
                    p = soup.new_tag('p', attrs={'class': 'calibre1'})
                    n.replace_with(p)
                    p.append(NavigableString(str(n).strip()))
                    stats['loose_text_wrapped'] = stats.get('loose_text_wrapped', 0) + 1
        if soup.title and soup.title.string:
            # drop download-site suffixes such as " - SomeSite.com"
            soup.title.string = re.sub(r'\s*-\s*[\w-]+\.(com|org|net)\s*$', '', soup.title.string)


def drop_empty(book):
    """Empty paragraphs left by the repairs (ids moved to the next block)."""
    for d in book.docs:
        for p in d.soup.find_all('p'):
            if not clean_space(p.get_text()) and not p.find(['img', 'svg', 'br']):
                if p.find(id=True) or p.get('id'):
                    continue
                p.decompose()


def run(folder, pdf=None, language='en', toc_depth='chapters', title=None):
    stats = {}
    book = Book(folder)
    layout = None
    if pdf:
        try:
            from pdflayout import Layout
            layout = Layout(pdf, title=title or book.title())
            stats['body_font_size'] = layout.body_size
        except (OSError, FileNotFoundError) as e:
            stats['layout_error'] = str(e)
    structure.remove_generated(book, stats)
    structure.demote_calibre_headings(book, stats)
    structure.strip_page_numbers(book, layout, stats)
    display = structure.split_glued_runs(book, layout, stats)
    merge_page_breaks(book, display, stats)
    drop_empty(book)
    headings, nav, first_main = structure.build_structure(book, layout, display, stats, toc_depth,
                                                             has_pdf=bool(pdf))
    small_repairs(book, stats, first_main)
    counts, share = structure.word_counts(book, headings)
    stats['words'] = counts
    stats['back_matter_share'] = share
    id_file = book.rechunk() or {}
    ncx_dir = os.path.dirname(book.ncx_href or '')
    rel = {k: os.path.relpath(v, ncx_dir or '.').replace(os.sep, '/') for k, v in id_file.items()}
    entries = structure.ncx_entries(nav, rel, '')
    book.write_ncx(entries, book.title())
    if first_main is not None and first_main.id in id_file:
        book.set_guide('text', f'{id_file[first_main.id]}#{first_main.id}', 'Start')
    book.save(language)
    stats['files'] = len(book.docs)
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('folder')
    ap.add_argument('--pdf')
    ap.add_argument('--title', help="the book's title, to recognise it as a running head")
    ap.add_argument('--language', default='en')
    ap.add_argument('--toc-depth', default='chapters', choices=['chapters', 'sections'])
    a = ap.parse_args()
    print(json.dumps(run(a.folder, a.pdf, a.language, a.toc_depth, a.title)))


if __name__ == '__main__':
    main()
