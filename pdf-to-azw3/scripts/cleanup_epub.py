"""Repair what a PDF leaves behind in a Calibre-converted EPUB (unzipped folder).

  python3 cleanup_epub.py <unzipped-epub-dir> [--language en]

Fixes, in order:
  - paragraphs split where a PDF page ended (joined back together)
  - words or whole lines the PDF repeats across a page break (removed)
  - figures that landed mid-sentence (moved after the whole paragraph)
  - section headings glued to the start of the next paragraph (split out as h3)
  - chapter openers ("CHAPTER 3" + title) -> centered h2 that starts a new page
  - contents entries (no indent), dedication (own page), standalone headings (h3)
  - loose text outside paragraphs, missing language tags, broken XML declaration
Prints a JSON line with counts of each fix.
"""
import argparse
import glob
import json
import re
import sys

import warnings
from bs4 import BeautifulSoup, NavigableString, XMLParsedAsHTMLWarning
warnings.filterwarnings('ignore', category=XMLParsedAsHTMLWarning)

END = tuple('.?!:;”"’)…—')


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
    """Remove an immediately repeated run of 6+ words inside one paragraph."""
    text = p.get_text()
    w = words(text)
    for size in range(min(30, len(w) // 2), 5, -1):
        for i in range(len(w) - 2 * size + 1):
            if w[i:i + size] == w[i + size:i + 2 * size]:
                return ' '.join(w[i:i + size])
    return None


ap = argparse.ArgumentParser()
ap.add_argument('folder')
ap.add_argument('--language', default='en')
args = ap.parse_args()

# Headings come from the book's own table of contents, when the PDF had one.
ncx_files = glob.glob(args.folder + '/**/*.ncx', recursive=True)
ncx = open(ncx_files[0], encoding='utf-8').read() if ncx_files else ''
HEADS = sorted({h.strip() for h in re.findall(r'<text>([^<]+)</text>', ncx) if 4 < len(h.strip()) < 90},
               key=len, reverse=True)
HEADS = [BeautifulSoup(h, 'lxml').get_text() for h in HEADS]

stats = {'merged': 0, 'overlap_removed': 0, 'inner_repeats': 0, 'headings_split': 0}
seen_chapter = False   # becomes True at the first chapter opener; carries across files
html_files = sorted(set(glob.glob(args.folder + '/**/*.html', recursive=True)) |
                    set(glob.glob(args.folder + '/**/*.xhtml', recursive=True)))
for f in html_files:
    soup = BeautifulSoup(open(f, encoding='utf-8').read(), 'lxml')
    def is_figure(el):
        return el.name == 'p' and not el.get_text().strip() and el.find('img') is not None

    ps = [p for p in soup.find_all('p') if not is_figure(p)]
    i = 0
    while i < len(ps) - 1:
        a, b = ps[i], ps[i + 1]
        at, bt = a.get_text().strip(), b.get_text().strip()
        k = overlap(at, bt) if at and bt else 0
        continues = bt[:1].islower() or k >= 2 or (bt[:1] in '“‘"\'(' and len(at) > 100)
        # b must follow a directly, or with only figures in between
        nxt, figs = a.find_next_sibling(), 0
        while nxt is not None and nxt is not b and is_figure(nxt):
            nxt, figs = nxt.find_next_sibling(), figs + 1
        index_line = re.search(r',\s*\d[\d–-]*\s*n?$', at)   # "accountability, 129, 135–37"
        if len(at) > 30 and bt and not at.endswith(END) and continues and nxt is b and not index_line:
            if k:
                drop_leading_words(b, k)
                stats['overlap_removed'] += 1
            m = re.search(r'\s(\d{1,4})$', at)
            if m and bt[:1].islower():
                # "...taught him more 4" + "than either": strip the 4 only when it is the
                # number of the page that just ended (calibre marks page starts as <a id="pN">)
                anchor = None
                for el in [a.find_next_sibling()] + [b]:
                    if el is not None:
                        anchor = el.find('a', id=re.compile(r'^p\d+$'))
                        if anchor:
                            break
                if anchor and int(m.group(1)) == int(anchor['id'][1:]) - 1:
                    for node in reversed(list(a.descendants)):
                        if isinstance(node, NavigableString) and node.strip():
                            node.replace_with(re.sub(r'\s\d{1,4}\s*$', '', str(node)))
                            break
                    stats['page_numbers_removed'] = stats.get('page_numbers_removed', 0) + 1
            if not at.endswith('-'):
                a.append(' ')
            for child in list(b.contents):
                a.append(child.extract())
            b.decompose()
            ps.pop(i + 1)
            stats['merged'] += 1
            if figs:
                stats['figures_moved_after_paragraph'] = stats.get('figures_moved_after_paragraph', 0) + figs
            continue  # the merged paragraph may continue onto the next page too
        i += 1
    for p in soup.find_all('p'):
        t = p.get_text().strip()
        for h in HEADS:
            rest = t[len(h):].lstrip()
            if t.startswith(h + ' ') and len(rest) > 40 and rest[:1] in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ“"‘':
                head = soup.new_tag('h3')
                head.string = h
                p.insert_before(head)
                drop_leading_words(p, len(h.split()))
                stats['headings_split'] += 1
                break
    # Chapter openers: "CHAPTER 3" + title line -> one centered h2 starting a new page
    LABEL = re.compile(r'^(CONTENTS|CHAPTER \d+|CHAPTER [IVXLC]+|PART \w+|PROLOGUE|EPILOGUE|PREFACE|FOREWORD|'
                       r'INTRODUCTION|CONCLUSION|AFTERWORD|ACKNOWLEDGMENTS|ACKNOWLEDGEMENTS|NOTES|INDEX|'
                       r'BIBLIOGRAPHY|SELECTED BIBLIOGRAPHY.*)$', re.I)
    for p in soup.find_all('p'):
        t = p.get_text().strip()
        if not LABEL.match(t) or p.find('a', href=True):
            continue
        h2 = soup.new_tag('h2')
        for child in list(p.contents):
            h2.append(child.extract())
        nxt = p.find_next_sibling('p')
        if nxt is not None and not re.match(r'^(ACKNOWLEDGE?MENTS|NOTES|INDEX|CONTENTS)$', t, re.I):
            nt = nxt.get_text().strip()
            if 0 < len(nt) < 90 and not nxt.find('a', href=True):
                h2.append(soup.new_tag('br'))
                span = soup.new_tag('span', attrs={'class': 'ctitle'})
                for child in list(nxt.contents):
                    span.append(child.extract())
                h2.append(span)
                nxt.decompose()
        p.replace_with(h2)
        stats['chapters'] = stats.get('chapters', 0) + 1
        if not re.match(r'^CONTENTS$', t, re.I):
            seen_chapter = True
    # Contents written as plain lines (no links): every short line after the
    # CONTENTS heading, up to the next heading, is a contents entry
    for h in soup.find_all('h2'):
        if h.get_text().strip().upper() != 'CONTENTS':
            continue
        sib = h.find_next_sibling()
        while sib is not None and sib.name not in ('h1', 'h2'):
            if sib.name == 'p' and 0 < len(sib.get_text().strip()) < 120:
                sib['class'] = 'tocentry'
                stats['toc_lines'] = stats.get('toc_lines', 0) + 1
            sib = sib.find_next_sibling()
    # Bold-only short lines inside chapters are section headings
    for p in soup.find_all('p'):
        if not seen_chapter and not p.find_previous('h2'):
            continue
        t = p.get_text().strip()
        bold = ''.join(b.get_text() for b in p.find_all(['b', 'strong'])).strip()
        if t and bold == t and len(t) < 90 and not t.endswith(('.', ',', ':', ';')) \
                and p.get('class') != 'tocentry' and not p.find('a', href=True):
            p.name = 'h3'
            p.attrs = {}
            stats['headings_marked'] = stats.get('headings_marked', 0) + 1
    # Contents entries (a paragraph that is just one link): no first-line indent
    for p in soup.find_all('p'):
        links = p.find_all('a', href=True)
        if len(links) == 1 and links[0].get_text().strip() == p.get_text().strip() and p.get_text().strip():
            p['class'] = 'tocentry'
    # A dedication ("To ...", italic, alone) starts its own page
    for p in soup.find_all('p'):
        t = p.get_text().strip()
        if re.match(r'^(To|For) ', t) and len(t) < 120 and p.find('i') and p.find('i').get_text().strip() == t:
            p['class'] = 'dedication'
    # Section headings that stand alone in the body -> h3
    headset = set(HEADS)
    for p in soup.find_all('p'):
        if p.get_text().strip() in headset and not p.find('a', href=True):
            p.name = 'h3'
            p.attrs = {}
            stats['headings_marked'] = stats.get('headings_marked', 0) + 1
    for p in soup.find_all('p'):
        rep = drop_repeats_inside(p)
        if rep:
            html = str(p)
            fixed = html.replace(rep + ' ' + rep, rep, 1)
            if fixed != html:
                p.replace_with(BeautifulSoup(fixed, 'lxml').p)
                stats['inner_repeats'] += 1
    # Wrap any loose text sitting directly in <body> in a paragraph
    if soup.body:
        for n in list(soup.body.children):
            if isinstance(n, NavigableString) and n.strip():
                p = soup.new_tag('p', attrs={'class': 'calibre1'})
                n.replace_with(p)
                p.append(NavigableString(str(n).strip()))
                stats['loose_text_wrapped'] = stats.get('loose_text_wrapped', 0) + 1
    if soup.html:
        soup.html['lang'] = args.language
        soup.html['xml:lang'] = args.language
    if soup.title and soup.title.string:
        # drop download-site suffixes such as " - SomeSite.com"
        soup.title.string = re.sub(r'\s*-\s*[\w-]+\.(com|org|net)\s*$', '', soup.title.string)
    for c in soup.find_all(string=lambda t: t.__class__.__name__ == 'Comment' and t.strip().startswith('?xml')):
        c.extract()
    out = str(soup)
    if not out.lstrip().startswith('<?xml'):
        out = "<?xml version='1.0' encoding='utf-8'?>\n" + out
    open(f, 'w', encoding='utf-8').write(out)
print(json.dumps(stats))
