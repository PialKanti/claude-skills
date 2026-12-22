"""Book structure for a calibre-converted PDF: chapters, sections, contents, matter.

Works on a booklib.Book as one spine-ordered sequence of blocks, so nothing is
missed where calibre split files. Called by cleanup_epub.py after the
page-break repairs; see build_structure().

Rules (all general, none tuned to one book):
- Headings come from the PDF's own outline when it has one, with its labels and
  hierarchy, plus any chapter detected in the text that the outline lacks. The
  staging NCX is not used: without a PDF outline, calibre fills it with its own
  guesses. Without an outline, headings are detected from the PDF's
  typography (pdflayout.Layout): chapter-level styles are the ones that open
  pages and are centred or clearly larger than body text; labels such as
  "Chapter 4", "PART ONE", "Prologue", "Index" are recognised in any style.
- A chapter opener (label + title + optional subtitle) becomes one h2 (h1 for
  a Part), the title found in the next block even across files.
- Every contents entry points at an id on its heading.
- Units are classified as front, main or back matter by their headings.
"""
import re

from bs4 import NavigableString, Tag

from booklib import (HEADINGS, NavPoint, classify, clean_space, embedded_label, is_bare_number, is_chapter_label, is_label,
                     is_part_label, label_key, norm, norm_prefix_end, split_element, split_label, words)

PAGE_ID = re.compile(r'^p(\d+)$')
FORWARD, BACKWARD = 40, 15
SENTENCE_END = tuple('.,;:')


class Heading:
    def __init__(self, role, blocks, label=None, title=None, nav=None, subtitle=None):
        self.role = role            # part | chapter | section
        self.blocks = blocks        # elements consumed (label, title, subtitle)
        self.label, self.title, self.subtitle = label, title, subtitle
        self.nav = nav              # NavPoint from the outline, if any
        self.toc_text = None        # contents label, when the outline's label had to be replaced
        self.run = None             # the display run it was detected from (detected mode)
        self.el = None              # the heading element built
        self.id = None
        self.depth = 1
        self.parent = None
        self.children = []
        self.matter = 'main'

    @property
    def text(self):
        return ': '.join(x for x in (self.label, self.title) if x) or ''

    @property
    def toc_label(self):
        if self.toc_text:
            return self.toc_text
        if self.nav is not None:
            return self.nav.label
        return self.text

    def keys(self):
        ks = {norm(self.text), norm(self.label or ''), norm(self.title or ''),
              label_key(self.label or ''), label_key(self.text)}
        if self.nav is not None:
            ks.add(norm(self.nav.label))
            lab, tit = split_label(self.nav.label)
            ks |= {norm(lab or ''), norm(tit or '')}
        return {k for k in ks if k}

    def __repr__(self):
        return f'Heading({self.role} {self.text!r})'


# ------------------------------------------------------------------ helpers
class Seq:
    """The live block sequence: a list of elements, plus their pages."""

    def __init__(self, book):
        self.book = book
        self.refresh()

    def refresh(self):
        self.els = [el for d in self.book.docs if not self.book.is_cover_doc(d) for el in d.blocks()]
        self.pages = page_spans(self.els)
        self.index = {id(e): k for k, e in enumerate(self.els)}
        self.ids = {}
        for k, e in enumerate(self.els):
            if e.get('id'):
                self.ids.setdefault(e['id'], k)
            for t in e.find_all(id=True):
                self.ids.setdefault(t['id'], k)

    def text(self, k):
        return clean_space(self.els[k].get_text())

    def next_nonempty(self, k):
        j = k + 1
        while j < len(self.els) and not self.text(j) and not self.els[j].find('img'):
            j += 1
        return j if j < len(self.els) else None

    def find_id(self, frag):
        return self.ids.get(frag)


def page_spans(els):
    """(start_page, end_page) of each block, from calibre's <a id="pN"> page anchors."""
    cur, out = 1, []
    for el in els:
        start = end = cur
        seen = False
        for node in el.descendants:
            if isinstance(node, NavigableString):
                if node.strip():
                    seen = True
            elif isinstance(node, Tag) and node.get('id') and PAGE_ID.match(node['id']):
                n = int(PAGE_ID.match(node['id']).group(1))
                if not seen:
                    start = n
                end = n
        if el.get('id') and PAGE_ID.match(el['id']):
            # the block itself is the anchor, or an anchor left loose between two blocks
            start = int(PAGE_ID.match(el['id']).group(1))
            end = max(start, end)
        cur = end
        out.append((start, end))
    return out


def is_figure(el):
    return el.name in ('p', 'div') and not clean_space(el.get_text()) and el.find(['img', 'svg']) is not None


def strip_page_numbers(book, layout, stats):
    """Remove page numbers and running heads/feet. With the PDF layout, only text that
    the PDF prints in a page margin is removed, so number-only chapter headings survive."""
    seq = Seq(book)
    if layout is not None and layout.pages:
        removed = _strip_furniture(seq, layout)
    else:
        removed = _strip_numbers(seq)
    if removed:
        stats['page_furniture_removed'] = removed


def _pieces(lines):
    """The texts to look for: each margin line whole, then the pieces it is printed in
    (calibre can make '12' and 'THE SALT ROAD' on one line into two paragraphs)."""
    return [' '.join(parts) for parts in lines] + [x for parts in lines if len(parts) > 1 for x in parts]


def _use(lines, text):
    """Mark a margin line, or the piece of it, as removed."""
    for parts in lines:
        if ' '.join(parts) == text:
            lines.remove(parts)
            return
    for parts in lines:
        if text in parts:
            parts.remove(text)
            return


def _strip_furniture(seq, layout):
    """Every margin line of the PDF is removed once, from the page it is printed on: as a
    block of its own at the start or end of the page, or glued to the text there."""
    left = {}
    for p, lines in layout.pages.items():
        found = [list(ln.parts) for ln in lines if layout.is_furniture(ln)]
        if found:
            left[p] = sorted(found, key=lambda parts: -len(' '.join(parts)))
    layout.left = left      # what could not be found; see is_running_head()
    removed = 0

    def take(pages, n):
        for p in pages:
            f = next((f for f in _pieces(left.get(p, ())) if norm(f) == n), None)
            if f is not None:
                _use(left[p], f)
                return True
        return False

    def is_margin(k):
        return any(norm(f) == norm(seq.text(k)) for f in _pieces(left.get(seq.pages[k][0], ())))
    prev_end = 0            # last page of the text before this block, margin lines not counted
    for k, el in enumerate(seq.els):
        start, end = seq.pages[k]
        t = clean_space(el.get_text())
        if not t:
            continue
        if el.name not in ('p', 'div') or el.find(['img', 'svg']):
            prev_end = end
            continue
        j = k + 1
        while j < len(seq.els) and seq.pages[j][0] == end and (not seq.text(j) or is_margin(j)):
            j += 1
        at_start = prev_end < start
        at_end = end > start or j >= len(seq.els) or seq.pages[j][0] > end
        if len(t) < 120 and (at_start or at_end) and take(range(start, end + 1), norm(t)):
            _remove_keep_ids(seq, k)
            removed += 1
            continue
        removed += _strip_glued(el, start, end, at_start, at_end, left)
        prev_end = end
    return removed


def _strip_glued(el, start, end, at_start, at_end, left):
    """Margin lines glued into a paragraph, next to the page breaks inside it or at its ends."""
    n = 0
    for page in range(start, end + 1):
        again = True
        while again:
            again = False
            for f in _pieces(left.get(page, ())):
                text, marks = _text_and_pages(el)
                target = norm(f)
                if not target:
                    continue
                # where this page's text starts and ends inside the block
                a = marks.get(page, 0 if at_start and page == start else None)
                later = [v for p, v in marks.items() if p > page]
                b = min(later) if later else len(text) if at_end and page == end else None
                roman = not f.strip().isdigit() and re.fullmatch(r'[ivxlcdm]+', f.strip().lower())
                cut = None
                if a is not None and not roman:
                    i = norm_prefix_end(text[a:], target)
                    if i and _boundary(text, a + i) and (text[a + i:].strip() or text[:a].strip()):
                        cut = (a, a + i)
                if cut is None and b is not None:
                    i = _norm_suffix_start(text[:b], target)
                    if i is not None and _boundary(text, i) and (text[:i].strip() or text[b:].strip()):
                        cut = (i, b)
                if cut:
                    _cut_text(el, *cut)
                    _use(left[page], f)
                    n += 1
                    again = True
                    break
    return n


def _boundary(text, i):
    """No word runs across position i."""
    return not (text[i - 1:i].isalnum() and text[i:i + 1].isalnum())


def _norm_suffix_start(text, target):
    """Index where the shortest suffix of `text` whose norm() equals `target` starts, or None."""
    for i in range(len(text) - 1, max(-1, len(text) - 200), -1):
        if not text[i].isalnum():
            continue
        n = norm(text[i:])
        if n == target and _boundary(text, i):
            return i
        if len(n) > len(target):
            return None
    return None


def _text_and_pages(el):
    """The block's text, and the position in it where each page's anchor stands."""
    pos, marks, parts = 0, {}, []
    for node in el.descendants:
        if isinstance(node, NavigableString):
            parts.append(str(node))
            pos += len(node)
        elif node.get('id') and PAGE_ID.match(node['id']):
            marks[int(PAGE_ID.match(node['id']).group(1))] = pos
    return ''.join(parts), marks


def _cut_text(el, a, b):
    """Delete characters a..b of the block's text, leaving one space where words meet."""
    text, _ = _text_and_pages(el)
    gap = ' ' if text[:a].strip() and text[b:].strip() and not text[:a][-1:].isspace() \
        and not text[b:b + 1].isspace() else ''
    pos = 0
    for node in list(el.descendants):
        if isinstance(node, NavigableString):
            s = str(node)
            lo, hi = max(a - pos, 0), min(b - pos, len(s))
            pos += len(s)
            if lo < hi:
                node.replace_with(s[:lo] + gap + s[hi:])
                gap = ''


def _strip_numbers(seq):
    """Without a layout: a number-only paragraph, or one glued to the end of the text,
    equal to the page that is ending."""
    removed = 0
    for k, el in enumerate(seq.els):
        t = clean_space(el.get_text())
        if not t or el.name not in ('p', 'div') or el.find(['img', 'svg']):
            continue
        start, end = seq.pages[k]
        if re.fullmatch(r'\d{1,4}', t) and int(t) in (start, end):
            _remove_keep_ids(seq, k)
            removed += 1
            continue
        m = re.search(r'\s(\d{1,4})$', t)
        nxt = seq.pages[k + 1][0] if k + 1 < len(seq.pages) else None
        if m and nxt and int(m.group(1)) == nxt - 1 and nxt > end:
            _strip_tail(el, len(m.group(1)))
            removed += 1
    return removed


def _remove_keep_ids(seq, k):
    """Delete block k but keep the ids (page anchors) it carries, moved to the start of the
    next block in reading order, which may be in the next file."""
    el = seq.els[k]
    ids = [x for x in [el.get('id')] + [t['id'] for t in el.find_all(id=True)] if x]
    nxt = seq.els[k + 1] if k + 1 < len(seq.els) else None
    into = nxt is not None and nxt.name in ('p', 'div') + HEADINGS
    for i, x in enumerate(ids):
        a = _soup_of(el).new_tag('a', id=x)
        if into:
            nxt.insert(i, a)
        else:
            (nxt if nxt is not None else el).insert_before(a)
    el.decompose()


def _strip_tail(el, n):
    """Drop the last n non-space characters of el's text (and the space before them)."""
    for node in reversed(list(el.descendants)):
        if isinstance(node, NavigableString) and node.strip():
            s = str(node).rstrip()
            cut = min(n, len(s))
            node.replace_with(s[:len(s) - cut].rstrip())
            n -= cut
            if n <= 0:
                break


def remove_generated(book, stats):
    """calibre's PDF input appends a 'Document Outline' page (a heading and link lists)."""
    n = 0
    for d in book.docs:
        for h in d.soup.find_all(HEADINGS):
            if norm(h.get_text()) == 'documentoutline':
                nxt = h.find_next_sibling()
                h.decompose()
                while nxt is not None and (nxt.name in ('ul', 'ol') or not clean_space(nxt.get_text())):
                    after = nxt.find_next_sibling()
                    nxt.decompose()
                    nxt = after
                n += 1
        for a in d.soup.find_all('a', id='outline'):
            if not clean_space(a.get_text()):
                a.decompose()
    if n:
        stats['generated_pages_removed'] = stats.get('generated_pages_removed', 0) + n


def demote_calibre_headings(book, stats):
    """calibre's heuristics turn some lines into h1-h6 on their own (a contents line,
    a page number). Headings are decided here instead, so they start as paragraphs."""
    n = 0
    for d in book.docs:
        if d.body is None:
            continue
        for h in d.body.find_all(HEADINGS):
            h.name = 'p'
            for attr in ('title', 'class'):
                if attr in h.attrs:
                    del h[attr]
            n += 1
    if n:
        stats['calibre_headings_demoted'] = n


def split_glued_runs(book, layout, stats):
    """A heading the PDF sets in its own style but calibre glued to the following
    text ('<b>Title</b> The clerk repaired…') is split into its own block."""
    if layout is None or not layout.runs:
        return {}
    seq = Seq(book)
    display = {}
    claimed = set()     # each run of the PDF is one heading, claimed by one block
    n = 0
    for k, el in enumerate(list(seq.els)):
        if el.name not in ('p', 'div') or el.find(['img', 'svg']):
            continue
        start, end = seq.pages[k]
        # a heading starts its block, so it is on the block's first page
        runs = [r for r in layout.runs_on(start) if id(r) not in claimed]
        cur = el
        for _ in range(4):
            t = clean_space(cur.get_text())
            run, how = _match(runs, t)
            if run is None:
                break
            if how == 'exact':
                display[id(cur)] = run
                claimed.add(id(run))
                break
            if not run.emph:
                break   # only a larger or bold heading is split off the text it is glued to
            raw = cur.get_text()
            cut = norm_prefix_end(raw, norm(run.text))
            rest = raw[cut:] if cut else ''
            if cut and raw[cut - 1:cut].isalnum() and raw[cut:cut + 1].isalnum():
                break   # never split inside a word
            if cut and re.sub(r'\W', '', raw[:cut]) != re.sub(r'\W', '', run.text):
                break   # 'The river town woke…' is text, not the heading 'The River Town'
            if not cut or not clean_space(rest):
                display[id(cur)] = run
                claimed.add(id(run))
                break
            head, tail = split_element(cur, cut)
            display[id(head)] = run
            claimed.add(id(run))
            n += 1
            runs = [r for r in runs if r is not run]
            cur = tail
    if n:
        stats['headings_split'] = stats.get('headings_split', 0) + n
    return display


def is_running_head(seq, k, layout):
    """A running head that strip_page_numbers could not place, still in the text as a
    block of its own. Never a heading, so never a contents target."""
    left = getattr(layout, 'left', None)
    if not left:
        return False
    start, end = seq.pages[k]
    n = norm(seq.text(k))
    return any(n == norm(f) for p in range(start, end + 1) for f in _pieces(left.get(p, ())))


def _match(runs, text):
    n = norm(text)
    if not n:
        return None, None
    best = None
    for r in runs:
        rn = norm(r.text)
        if not rn:
            continue
        if rn == n:
            return r, 'exact'
        if n.startswith(rn) and len(n) > len(rn) and (best is None or len(rn) > len(norm(best.text))):
            best = r
    return (best, 'prefix') if best else (None, None)


# ------------------------------------------------------------------ contents region
def contents_region(seq, display, use_labels=True):
    """Indices of the printed contents page lines: short blocks after a CONTENTS heading,
    until a new page opens with a heading or body text starts."""
    out = []
    k = 0
    while k < len(seq.els):
        if norm(seq.text(k)) in ('contents', 'tableofcontents') and len(seq.text(k)) < 40:
            start = k
            j = k + 1
            last_page = seq.pages[k][1]
            while j < len(seq.els):
                t = seq.text(j)
                pg = seq.pages[j][0]
                if seq.els[j].name in HEADINGS:
                    break
                if not t:
                    j += 1
                    continue
                if len(t) > 160:
                    break
                run = display.get(id(seq.els[j]))
                # a new page that opens with a heading ends the contents; contents lines that
                # run onto a new page are set in the body style (labels like "Chapter 23" too)
                if pg != last_page and (run is not None and run.emph and run.first_on_page or
                                        use_labels and is_label(t)):
                    break
                if pg > seq.pages[start][0] + 6:
                    break
                out.append(j)
                last_page = seq.pages[j][1]
                j += 1
            k = j
        else:
            k += 1
    return out


TOC_LINE = re.compile(r'(?:\s*[.·…•_ ]{2,}\s*|\s+)(?:\d{1,4}|[ivxlcdm]{1,7})\s*$', re.I)


def toc_line_text(t):
    t = clean_space(t)
    t = TOC_LINE.sub('', t)
    return re.sub(r'[.·…•_ ]{3,}$', '', t).strip()


# ------------------------------------------------------------------ outline mode
def outline_points(book, layout=None, has_pdf=False):
    """The PDF outline's entries. With a PDF they are read from the PDF itself, never from
    the staging NCX, which calibre fills with its own guesses when there is no outline."""
    if has_pdf or layout is not None:
        pts = []

        def walk(entries, depth, parent):
            for label, page, kids in entries:
                p = NavPoint(label, f'#p{page}' if page else '', depth, parent)
                if parent is not None:
                    parent.children.append(p)
                pts.append(p)
                walk(kids, depth + 1, p)
        walk(layout.outline if layout is not None else [], 1, None)
    else:
        pts = book.toc_points()
    pts = [p for p in pts if p.label and norm(p.label) not in ('start', 'documentoutline')]
    return pts if len(pts) >= 2 else []


def match_outline(seq, points, toc_idx, display, layout=None):
    """Find the heading block(s) for every outline entry, searching forward from the
    entry's old target, then backward within a window, then the whole book."""
    skip = set(toc_idx)
    headings, unmatched = [], []
    last = -1
    for p in points:
        frag = p.src.partition('#')[2]
        start = seq.find_id(frag) if frag else None
        if start is None:
            fname = p.src.partition('#')[0]
            start = next((k for k, e in enumerate(seq.els) if _doc_href(seq, e) == fname), last + 1)
        start = max(start, last + 1)
        order = list(range(start, min(len(seq.els), start + FORWARD))) + \
            list(range(start - 1, max(last, start - BACKWARD - 1), -1))
        found = None
        for k in order:
            if k in skip or is_running_head(seq, k, layout):
                continue
            found = _try_entry(seq, k, p, display)
            if found:
                break
        if not found:
            for k in range(last + 1, len(seq.els)):
                if k not in skip and not is_running_head(seq, k, layout):
                    found = _try_entry(seq, k, p, display, strict=True)
                    if found:
                        break
        if not found:
            unmatched.append(p.label)
            continue
        blocks, label, title, override = found
        h = Heading(None, blocks, label, title, nav=p)
        h.toc_text = override
        headings.append(h)
        last = max(seq.index[id(b)] for b in blocks)
    return headings, unmatched


def _doc_href(seq, el):
    for d in seq.book.docs:
        if el in d.soup.descendants:
            return d.href
    return None


def _try_entry(seq, k, p, display, strict=False):
    """Does the outline entry p start at block k? Returns (blocks, label, title, toc_override)."""
    el = seq.els[k]
    if el.name not in ('p', 'div') + HEADINGS or el.find('a', href=True) or el.find(['img', 'svg']):
        return None
    t = seq.text(k)
    if not t or len(t) > 2000:
        return None
    nt, L = norm(t), norm(p.label)
    lab, title = split_label(p.label)
    nl, ntt = norm(lab or ''), norm(title or '')
    if not L:
        return None
    if nt == L:
        if lab and title:
            return [el], lab, title, None
        return [el], (p.label if lab else None), (None if lab else p.label), None
    if lab and nl and nt == nl:
        j = seq.next_nonempty(k)
        if title and j is not None:
            tj = norm(seq.text(j))
            if tj == ntt:
                return [el, seq.els[j]], lab, title, None
            if tj.startswith(ntt) and _can_split(seq, j, ntt, display):
                head, _ = split_element(seq.els[j], norm_prefix_end(seq.els[j].get_text(), ntt))
                seq.refresh()
                return [el, head], lab, title, None
        return [el], lab, title, None
    if title and ntt and nt == ntt:
        return [el], lab, title, None
    # glued: "CHAPTER 1 The River Town Once upon…" or "Title The text…"
    for target in (L, nl + ntt if lab and title else None, ntt if title else None):
        if target and nt.startswith(target) and len(nt) > len(target) and _can_split(seq, k, target, display):
            cut = norm_prefix_end(el.get_text(), target)
            if cut:
                head, _ = split_element(el, cut)
                seq.refresh()
                return [head], lab, title, None
    if strict:
        return None
    # the label printed over several short blocks ("PRIDE." "and" "PREJUDICE"), or an
    # outline label that runs a caption into the chapter label ("A caption. CHAPTER III.")
    if len(t) <= 250 and L.startswith(nt):
        blocks, acc, j = [el], nt, k
        while len(blocks) < 4 and acc != L:
            j = seq.next_nonempty(j)
            if j is None or len(seq.text(j)) > 250 or seq.els[j].find('a', href=True):
                break
            tj = norm(seq.text(j))
            if not tj or not L.startswith(acc + tj):
                break
            blocks.append(seq.els[j])
            acc += tj
        if acc == L and len(blocks) > 1:
            texts = [clean_space(b.get_text()) for b in blocks]
            li = next((i for i, x in enumerate(texts) if is_chapter_label(x)), None)
            if li is None:
                return blocks, None, ' '.join(texts), None
            hb, ht = blocks[li:], texts[li:]
            tt = ' '.join(ht[1:]) or None
            return hb, ht[0], tt, (_join(ht[0], tt) if li else None)
    # a chapter label inside a longer outline label: the heading is the label
    emb = embedded_label(p.label)
    if emb and nt == norm(emb) and len(t) <= 80:
        return [el], t, None, t
    return None


def _join(label, title):
    if not title:
        return label
    return f'{label} {title}' if label.rstrip()[-1:] in '.:;—–-' else f'{label}: {title}'


def _can_split(seq, k, target, display):
    """Splitting a heading off the start of a paragraph needs evidence it is one."""
    el = seq.els[k]
    run = display.get(id(el))
    if run is not None and norm(run.text) == target:
        return True
    first_bold = el.find(['b', 'strong'])
    if first_bold is not None and norm(first_bold.get_text()) == target and \
            el.get_text().lstrip().startswith(first_bold.get_text().strip()[:3]):
        return True
    rest = el.get_text()[norm_prefix_end(el.get_text(), target) or 0:].lstrip()
    return len(rest) > 40 and rest[:1] in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ“"‘'


def roles_from_outline(headings):
    """Part / chapter / section from the outline tree."""
    byn = {id(h.nav): h for h in headings}

    def chapter_like(p):
        lab = split_label(p.label)[0]
        return bool(p.children) or bool(lab and is_chapter_label(lab))
    for h in headings:
        p = h.nav
        parent = p.parent
        while parent is not None and id(parent) not in byn:
            parent = parent.parent
        h.parent = byn.get(id(parent)) if parent is not None else None
        if parent is None and p.children and (is_part_label(p.label) or
                                              sum(chapter_like(c) for c in p.children) >= 2):
            h.role = 'part'
        elif h.parent is None or h.parent.role == 'part':
            h.role = 'chapter'
        else:
            h.role = 'section'
    for h in headings:
        if h.parent is not None:
            h.parent.children.append(h)


def add_missing_chapters(seq, headings, toc_idx, display, layout):
    """Chapters found in the text that the outline lacks, put in their place among its
    headings. Only clear ones: a chapter or matter label set as a heading, or a title in
    the style of the outline's own chapters at the top of a page."""
    if not headings:
        return []
    used = {id(b) for h in headings for b in h.blocks}
    first_page = min(seq.pages[seq.index[id(h.blocks[0])]][0] for h in headings)
    styles = {r.key for h in headings if h.role in ('part', 'chapter')
              for r in (display.get(id(b)) for b in h.blocks) if r is not None and r.emph}
    # before the first numbered chapter, an unlabelled title is a dedication or a title page
    first_numbered = next((seq.index[id(h.blocks[0])] for h in headings if h.role in ('part', 'chapter') and
                           h.label and is_chapter_label(h.label)), 0)
    with_sections = any(h.role == 'section' for h in headings)
    has_runs = layout is not None and bool(layout.runs)
    added = []

    def position(h):
        return seq.index[id(h.blocks[0])]

    for d in detect_headings(seq, toc_idx, display, layout):
        if d.role == 'section' or any(id(b) in used for b in d.blocks) or (has_runs and d.run is None):
            continue
        k = position(d)
        at = next((i for i, h in enumerate(headings) if position(h) > k), len(headings))
        if d.label:
            if norm(d.label) in ('contents', 'tableofcontents'):
                continue    # build_structure adds the contents page itself
            # the same label again under the same Part is a repeat, not a chapter
            lo = next((i for i in range(at - 1, -1, -1) if headings[i].role == 'part'), 0)
            hi = next((i for i in range(at, len(headings)) if headings[i].role == 'part'), len(headings))
            key = label_key(d.label) or norm(d.label)
            if any(key in (label_key(h.label or ''), norm(h.label or '')) for h in headings[lo:hi]):
                continue
        else:
            follows = at > 0 and seq.next_nonempty(max(seq.index[id(b)] for b in headings[at - 1].blocks)) == k
            if d.run is None or d.run.key not in styles or not d.run.first_on_page or follows or \
                    d.run.page <= first_page or k < first_numbered or _caption_like(d.title) or \
                    any(norm(d.title) in h.keys() for h in headings):
                continue
        prev = next((h for h in reversed(headings[:at]) if h.role != 'section'), None)
        d.parent = None
        if d.role != 'part' and prev is not None and classify(d.text) != 'back':
            d.parent = prev if prev.role == 'part' else prev.parent
        if d.parent is not None:
            d.parent.children.append(d)
        new = [d]
        if with_sections:
            new += [c for c in d.children if c.role == 'section' and not any(id(b) in used for b in c.blocks)
                    and (at == len(headings) or position(c) < position(headings[at]))]
        d.children = new[1:]
        # sections that follow belong to this chapter, not to the one before it
        for h in headings[at:]:
            if h.role != 'section':
                break
            if h.parent is not None and h.parent.role != 'section':
                h.parent.children.remove(h)
                h.parent = d
                d.children.append(h)
        headings[at:at] = new
        used |= {id(b) for h in new for b in h.blocks}
        added.append(d)
    return added


# ------------------------------------------------------------------ detected mode
def detect_headings(seq, toc_idx, display, layout):
    skip = set(toc_idx)
    title_page_end = 0
    if layout is not None and layout.pages and len(layout.pages) > 3:
        p1 = layout.pages.get(1, [])
        if sum(len(l.text) for l in p1 if not l.size or l.size <= layout.body_size * 1.05) < 200:
            title_page_end = 1
    # which styles open pages (chapter-level)?
    stats = {}
    for k, el in enumerate(seq.els):
        r = display.get(id(el))
        if r is None or seq.pages[k][0] <= title_page_end:
            continue
        s = stats.setdefault(r.key, [0, 0, r])
        s[0] += 1
        s[1] += bool(r.first_on_page)
    chapter_keys = {key for key, (n, top, r) in stats.items()
                    if r.emph and top / n >= 0.6 and (r.ratio >= 1.3 or r.centred)}
    out = []
    k = 0
    cur_chapter = None
    while k < len(seq.els):
        el = seq.els[k]
        t = seq.text(k)
        if k in skip or not t or is_running_head(seq, k, layout) or el.find('a', href=True) or el.find(['img', 'svg']) or \
                seq.pages[k][0] <= title_page_end or el.name not in ('p', 'div') + HEADINGS:
            k += 1
            continue
        r = display.get(id(el))
        bold_only = _bold_only(el)
        big = r is not None and (r.key in chapter_keys)
        lab_ok = is_label(t, allow_bare_number=bool(r is not None and r.ratio >= 1.5 and r.first_on_page))
        if lab_ok and layout is not None and layout.runs and r is None and classify(t) == 'main' \
                and not is_chapter_label(t):
            lab_ok = False   # 'Introduction' in running text is not a heading
        if layout is None or not layout.runs:
            lab_ok = is_label(t)
        if lab_ok or (big and len(t) <= 250):
            lab, title = (t.rstrip(':.'), None) if lab_ok else split_label(t)
            blocks = [el]
            j = seq.next_nonempty(k)
            sub = None
            if lab_ok and j is not None and j not in skip:
                rj = display.get(id(seq.els[j]))
                tj = seq.text(j)
                title_like = (rj is not None and (rj.centred or rj.ratio >= 1.3 or rj.key in chapter_keys)) if \
                    (layout is not None and layout.runs) else (_bold_only(seq.els[j]) and len(tj) < 120)
                # a Part's title is on its own page; what opens the next page is a chapter
                if is_part_label(lab) and seq.pages[j][0] != seq.pages[k][1]:
                    title_like = False
                if title_like and len(tj) <= 250 and not is_label(tj, allow_bare_number=True) and not seq.els[j].find('a', href=True):
                    title = tj
                    blocks.append(seq.els[j])
                    jj = seq.next_nonempty(j)
                    if jj is not None and layout is not None:
                        rs = display.get(id(seq.els[jj]))
                        if rs is not None and rs.centred and rs.page == rj.page and \
                                rs.size < rj.size and rs.key not in chapter_keys and not is_label(seq.text(jj)):
                            sub = seq.text(jj)
                            blocks.append(seq.els[jj])
            role = 'part' if is_part_label(lab or t) else 'chapter'
            h = Heading(role, blocks, lab, title, subtitle=sub)
            h.run = r
            out.append(h)
            cur_chapter = h
            k = seq.index[id(blocks[-1])] + 1
            continue
        section_cue = (r is not None and r.emph) if (layout is not None and layout.runs) else bold_only
        if cur_chapter is not None and section_cue and len(t) <= 250 and \
                not t.rstrip('”’"\')]').endswith(SENTENCE_END) and \
                classify(cur_chapter.text) == 'main':
            j = seq.next_nonempty(k)
            if j is not None and len(seq.text(j)) > 0:
                out.append(Heading('section', [el], None, t))
        k += 1
    # a Part only makes sense above chapters; a lone 'Part' label in a book without
    # other chapters is a chapter
    if not any(h.role == 'chapter' for h in out):
        for h in out:
            if h.role == 'part':
                h.role = 'chapter'
    parent_part = parent_ch = None
    for h in out:
        if h.role == 'part':
            parent_part, parent_ch, h.parent = h, None, None
        elif h.role == 'chapter':
            if classify(h.text) != 'main' and parent_part is not None and classify(h.text) == 'back':
                parent_part = None
            h.parent = parent_part
            parent_ch = h
        else:
            h.parent = parent_ch
        if h.parent is not None:
            h.parent.children.append(h)
    return out


def _bold_only(el):
    t = clean_space(el.get_text())
    b = clean_space(''.join(x.get_text() for x in el.find_all(['b', 'strong'])))
    return bool(t) and b == t


# ------------------------------------------------------------------ build headings
def build_heading(soup_of, h, ids):
    first = h.blocks[0]
    soup = soup_of(first)
    level, p = 1, h.parent
    while p is not None and p.role == 'section':
        level, p = level + 1, p.parent
    tag = {'part': 'h1', 'chapter': 'h2'}.get(h.role, 'h3' if level == 1 else 'h4')
    new = soup.new_tag(tag)
    new['class'] = {'part': 'part', 'chapter': 'chapter'}.get(h.role, 'section')
    anchors = []
    for b in h.blocks:
        for t in b.find_all(id=True):
            if t is not b:
                anchors.append(t['id'])
        if b.get('id'):
            anchors.append(b['id'])
    for aid in anchors:
        new.append(soup.new_tag('a', id=aid))

    def span(cls, text, src=None):
        s = soup.new_tag('span', attrs={'class': cls})
        if src is not None:
            for ch in list(src.contents):
                if isinstance(ch, Tag) and ch.get('id'):
                    del ch['id']
                    if not clean_space(ch.get_text()):
                        ch.decompose()
                        continue
                s.append(ch.extract())
        else:
            s.string = text
        return s
    srcs = list(h.blocks)
    if h.role in ('part', 'chapter'):
        parts = []
        if h.label:
            src = srcs.pop(0) if srcs and norm(srcs[0].get_text()) == norm(h.label) else None
            parts.append(span('clabel', h.label, src))
        if h.title:
            src = srcs.pop(0) if srcs and norm(srcs[0].get_text()) == norm(h.title) else None
            parts.append(span('ctitle', h.title, src))
        if h.subtitle:
            src = srcs.pop(0) if srcs else None
            parts.append(span('csub', h.subtitle, src))
        for k, sp in enumerate(parts):
            if k:
                new.append(' ')
            new.append(sp)
        # anything consumed but not placed (e.g. label+title printed in one block)
        placed = norm(' '.join(x or '' for x in (h.label, h.title, h.subtitle)))
        for s in srcs:
            # a block that is part of a title printed over several lines is already in it
            if clean_space(s.get_text()) and norm(s.get_text()) not in placed:
                new.append(' ')
                new.append(span('ctitle', None, s))
    else:
        for ch in list(first.contents):
            if isinstance(ch, Tag) and ch.get('id'):
                del ch['id']
                if not clean_space(ch.get_text()):
                    ch.decompose()
                    continue
            new.append(ch.extract())
    hid = _new_id(ids)
    new['id'] = hid
    first.replace_with(new)
    for b in h.blocks[1:]:
        b.decompose()
    h.el, h.id = new, hid
    return new


def _new_id(ids):
    k = len(ids) + 1
    while f'h{k:04d}' in ids:
        k += 1
    ids.add(f'h{k:04d}')
    return f'h{k:04d}'


def link_contents(seq, toc_idx, headings, stats):
    """Plain contents lines -> links to their headings."""
    keymap = {}
    for h in headings:
        for key in h.keys():
            keymap.setdefault(key, h)
    linked = unmatched = 0
    misses = []
    prev = None
    for k in toc_idx:
        el = seq.els[k]
        raw = clean_space(el.get_text())
        link = el.find('a', href=True)
        if link is not None:
            # a link kept from the PDF points at a page; point it at the heading instead
            t = toc_line_text(raw)
            h = keymap.get(norm(raw)) or keymap.get(norm(t)) or keymap.get(label_key(raw)) or \
                keymap.get(label_key(t))
            el['class'] = 'tocentry' + ('' if h is None or h.role != 'section' else ' tocsection')
            if h is not None:
                link['href'] = '#' + h.id
                linked += 1
            prev = el
            continue
        if prev is not None and (is_bare_number(raw) or re.fullmatch(r'[.·…•_ ]*\d{1,4}', raw)):
            # the page number of the previous entry, set on a line of its own
            target = prev.find('a', href=True) or prev
            target.append(' ' + raw.strip(' .·…•_'))
            el.decompose()
            continue
        t = toc_line_text(el.get_text())
        if not t:
            continue
        prev = el
        # "Letter 3" is a whole label; "Letter 3 ..... 41" ends in a page number
        h = keymap.get(norm(raw)) or keymap.get(norm(t)) or keymap.get(label_key(raw)) or \
            keymap.get(label_key(t))
        el['class'] = 'tocentry' + ('' if h is None or h.role != 'section' else ' tocsection')
        if h is None:
            unmatched += 1
            misses.append(t[:80])
            continue
        soup = _soup_of(el)
        a = soup.new_tag('a', href='#' + h.id)
        for ch in list(el.contents):
            a.append(ch.extract())
        el.append(a)
        linked += 1
    if toc_idx:
        stats['toc_lines_linked'] = linked
        if unmatched:
            stats['toc_lines_unmatched'] = misses


def _soup_of(el):
    p = el
    while p.parent is not None:
        p = p.parent
    return p


def generated_contents(book, seq, headings, before_el):
    """A linked front-matter contents page (only when the book prints none)."""
    soup = _soup_of(before_el)
    wrap = []
    h2 = soup.new_tag('h2', attrs={'class': 'chapter', 'id': 'gen-contents'})
    sp = soup.new_tag('span', attrs={'class': 'clabel'})
    sp.string = 'Contents'
    h2.append(sp)
    wrap.append(h2)
    for h in headings:
        p = soup.new_tag('p', attrs={'class': 'tocentry' + (' tocsection' if h.role == 'section' else '')})
        a = soup.new_tag('a', href='#' + h.id)
        a.string = h.toc_label
        p.append(a)
        wrap.append(p)
    for w in wrap:
        before_el.insert_before(w)
    return h2


# ------------------------------------------------------------------ main entry
def merge_split_openers(seq, headings, removed):
    """A chapter entry that is a bare label ('STAVE ONE.', 'CHAPTER 4') followed directly, on
    the same page or at the top of the next, by an unlabelled heading (its first child, or the
    next sibling): that heading is the chapter's title. Both become one opener and one contents
    entry. A Part never takes another entry's heading, and a chapter label or a bare number
    ('I', '7') is never a title."""
    i = 0
    n_merged = 0
    while i < len(headings) - 1:
        h, n = headings[i], headings[i + 1]
        if h.role == 'chapter' and h.label and not h.title and is_chapter_label(h.label) \
                and not n.label and n.role != 'part' and (n.parent is h or n.parent is h.parent):
            last = max(seq.index[id(b)] for b in h.blocks)
            j = seq.next_nonempty(last)
            nt = clean_space(n.blocks[0].get_text())
            if j is not None and seq.els[j] is n.blocks[0] and len(nt) <= 250 and \
                    not is_label(nt, allow_bare_number=True) and seq.pages[j][0] - seq.pages[last][1] <= 1:
                h.title = n.text
                h.blocks += n.blocks
                if n in h.children:
                    h.children.remove(n)
                elif n.parent is not None:
                    n.parent.children.remove(n)
                for c in n.children:
                    c.parent = h
                    h.children.append(c)
                h.toc_text = _join(h.toc_label, h.title)
                if n.nav is not None:
                    removed.append(n.nav)
                headings.pop(i + 1)
                n_merged += 1
                continue
        i += 1
    return n_merged


def _unit_is_empty(seq, headings, i):
    """No text of its own between heading i and the next heading (title-page connectors
    such as 'by' or 'and' don't count)."""
    last = max(seq.index[id(b)] for b in headings[i].blocks)
    stop = seq.index[id(headings[i + 1].blocks[0])] if i + 1 < len(headings) else len(seq.els)
    if any(seq.els[k].find(['img', 'svg']) for k in range(last + 1, stop)):
        return False
    return sum(words(seq.text(k)) for k in range(last + 1, stop)) <= 3


def join_title_lines(seq, headings):
    """Two title-only chapter headings in the same style, on the same page, with nothing
    between them, are one title printed over two lines."""
    i, n = 0, 0
    while i < len(headings) - 1:
        a, b = headings[i], headings[i + 1]
        if a.role == b.role == 'chapter' and not a.label and not b.label and a.run is not None and \
                b.run is not None and a.run.key == b.run.key and a.run.page == b.run.page and \
                not a.children and _unit_is_empty(seq, headings, i) and \
                len(a.title or '') + len(b.title or '') <= 250:
            a.title = clean_space(f'{a.title} {b.title}')
            a.blocks += b.blocks
            a.children = b.children
            for c in a.children:
                c.parent = a
            headings.pop(i + 1)
            n += 1
            continue
        i += 1
    return n


def _caption_like(t):
    """A sentence or a quotation, not a title."""
    t = (t or '').strip()
    return bool(t) and (t.rstrip('”’"\')]').endswith(('.', '!', '?', ',', ';', ':')) or t[:1] in '“"‘\'')


def drop_captions(headings):
    """In a book that numbers its chapters, a title-only 'chapter' between numbered ones
    that is a sentence or a quotation is a caption or pull quote set in large type."""
    labelled = [i for i, h in enumerate(headings) if h.role == 'chapter' and h.label and is_chapter_label(h.label)]
    if len(labelled) < 3:
        return 0
    drop = []
    for i in range(labelled[0] + 1, labelled[-1]):
        h = headings[i]
        if h.role == 'chapter' and not h.label and _caption_like(h.title):
            drop.append(i)
    for i in reversed(drop):
        for c in headings[i].children:
            c.parent = None
        headings.pop(i)
    return len(drop)


def drop_listing_lines(seq, headings):
    """A chapter-level heading with nothing under it whose text comes back later as a
    heading is a line of a contents or illustrations listing, not a chapter."""
    later = {}
    for i, h in enumerate(headings):
        if h.role in ('part', 'chapter'):
            later.setdefault(norm(h.text), []).append(i)
    drop = set()
    for i, h in enumerate(headings):
        if h.role in ('part', 'chapter') and h.nav is None and any(j > i for j in later[norm(h.text)]) \
                and _unit_is_empty(seq, headings, i):
            drop.add(i)
    for i in sorted(drop, reverse=True):
        for c in headings[i].children:
            c.parent = None
        headings.pop(i)
    return len(drop)


def merge_title_lines(seq, headings, removed):
    """Title-page lines that an outline lists one by one ('A CHRISTMAS CAROL', 'IN PROSE',
    'A Ghost Story…') become one front-matter unit with one contents entry."""
    merged = 0
    i = 0
    while i < len(headings):
        h = headings[i]

        def title_line(x):
            return x.role in ('part', 'chapter') and x.matter == 'front' and not x.label and \
                not is_label(x.text) and not x.children
        if title_line(h) or (h.role in ('part', 'chapter') and h.matter == 'front' and not h.label):
            j = i
            while j + 1 < len(headings) and _unit_is_empty(seq, headings, j) and title_line(headings[j + 1]):
                j += 1
            for x in headings[i + 1:j + 1]:
                if x.nav is not None:
                    removed.append(x.nav)
                for c in x.children:
                    c.parent = h
                    h.children.append(c)
                merged += 1
            del headings[i + 1:j + 1]
        i += 1
    return merged


def classify_matter(headings):
    """front / main / back for every heading; returns the first main-text heading."""
    chapter_level = [h for h in headings if h.role in ('part', 'chapter')]
    for h in chapter_level:
        h.matter = classify(h.text if h.nav is None or h.toc_text else h.nav.label)
    # when the book labels its chapters ('Chapter 1', 'Prologue'), unlabelled units
    # before the first labelled one are front matter (title pages, blurbs, boilerplate)
    labelled = [h for h in chapter_level if h.matter == 'main' and
                ((h.label and is_chapter_label(h.label)) or
                 (h.nav is not None and is_chapter_label(split_label(h.nav.label)[0] or '')))]
    if labelled:
        for h in chapter_level:
            if h is labelled[0]:
                break
            if h.matter == 'main' and not (h.label and is_chapter_label(h.label)):
                h.matter = 'front'
    first_main = next((h for h in chapter_level if h.matter == 'main'), None)
    if first_main is not None:
        for h in chapter_level[:chapter_level.index(first_main)]:
            h.matter = 'front'
    for h in headings:
        if h.role == 'section':
            p = h.parent
            while p is not None and p.role == 'section':
                p = p.parent
            h.matter = p.matter if p is not None else 'main'
    return first_main


def build_structure(book, layout, display, stats, toc_depth='chapters', has_pdf=False):
    seq = Seq(book)
    use_labels = layout is None or not layout.runs
    toc_idx = contents_region(seq, display, use_labels)
    points = outline_points(book, layout, has_pdf)
    removed = []
    headings = None
    if points:
        detected = detect_headings(seq, toc_idx, display, layout)
        numbered = [h for h in detected if h.role in ('part', 'chapter') and h.label and is_chapter_label(h.label)]
        headings, unmatched = match_outline(seq, points, toc_idx, display, layout)
        roles_from_outline(headings)
        n_out = sum(h.role in ('part', 'chapter') for h in headings)
        if len(numbered) >= 4 and n_out < 0.5 * len(numbered):
            # an outline that misses most chapters the text itself numbers is not the book's structure
            stats['outline_rejected'] = (f'the outline has {n_out} chapter-level entries; the text has '
                                         f'{len(numbered)} numbered chapters')
            headings = None
            seq.refresh()
            toc_idx = contents_region(seq, display, use_labels)
        else:
            stats['toc_source'] = 'outline'
            stats['outline_entries'] = len(points)
            stats['outline_top'] = sum(1 for p in points if p.parent is None)
            if unmatched:
                stats['unmatched_toc'] = unmatched
            seq.refresh()
            toc_idx = contents_region(seq, display, use_labels)
            added = add_missing_chapters(seq, headings, toc_idx, display, layout)
            if added:
                stats['chapters_added'] = [h.text for h in added]
    if headings is None:
        headings = detect_headings(seq, toc_idx, display, layout)
        stats['toc_source'] = 'detected'
        n = join_title_lines(seq, headings)
        if n:
            stats['title_lines_joined'] = n
        n = drop_listing_lines(seq, headings)
        if n:
            stats['listing_lines_dropped'] = n
        n = drop_captions(headings)
        if n:
            stats['captions_not_chapters'] = n
    seq.refresh()
    toc_idx = contents_region(seq, display, use_labels)
    # contents page heading itself is a chapter-level front-matter unit
    have = {id(b) for h in headings for b in h.blocks}
    for k in range(len(seq.els)):
        t = seq.text(k)
        if norm(t) in ('contents', 'tableofcontents') and len(t) < 40 and id(seq.els[k]) not in have \
                and k not in toc_idx:
            pos = next((i for i, h in enumerate(headings) if seq.index.get(id(h.blocks[0]), 1e9) > k), len(headings))
            headings.insert(pos, Heading('chapter', [seq.els[k]], t, None))
    n = merge_split_openers(seq, headings, removed)
    if n:
        stats['titles_merged'] = n
    first_main = classify_matter(headings)
    n = merge_title_lines(seq, headings, removed)
    if n:
        stats['title_lines_merged'] = n
    # depth
    for h in headings:
        d, p = 1, h.parent
        while p is not None:
            d, p = d + 1, p.parent
        h.depth = d
    # build heading elements
    ids = {t['id'] for d in book.docs for t in d.soup.find_all(id=True)}
    for h in headings:
        build_heading(_soup_of, h, ids)
    seq.refresh()
    if toc_idx:
        link_contents(seq, contents_region(seq, {}, use_labels=False), headings, stats)
    # generated contents, if the reader would otherwise lose section navigation
    has_printed = any(norm(clean_space(h.el.get_text())) in ('contents', 'tableofcontents') for h in headings)
    nav_heads = [h for h in headings if toc_depth == 'sections' or h.role != 'section']
    if toc_depth == 'chapters' and not has_printed and any(h.role == 'section' for h in headings) \
            and first_main is not None:
        g = generated_contents(book, seq, headings, first_main.el)
        gh = Heading('chapter', [g], 'Contents', None)
        gh.el, gh.id, gh.matter, gh.depth = g, 'gen-contents', 'front', 1
        headings.insert(headings.index(first_main), gh)
        nav_heads.insert(nav_heads.index(first_main), gh)
        stats['contents_page_generated'] = True
    if stats.get('toc_source') == 'outline':
        # the outline's top-level entries, plus chapter-level units the cleanup added
        stats['expected_top'] = stats['outline_top'] - sum(1 for p in removed if p.parent is None) + sum(
            1 for h in nav_heads if h.nav is None and h.parent is None)
    stats['parts'] = sum(h.role == 'part' for h in headings)
    stats['chapters'] = sum(h.role == 'chapter' for h in headings)
    stats['sections'] = sum(h.role == 'section' for h in headings)
    stats['toc_depth'] = toc_depth
    stats['start_reading'] = (first_main.toc_label if first_main is not None else None)
    stats['headings'] = [{'role': h.role, 'label': h.label, 'title': h.title, 'toc': h.toc_label,
                          'matter': h.matter, 'id': h.id} for h in headings]
    return headings, nav_heads, first_main


def word_counts(book, headings):
    """Words in front, main and back matter, by chapter-level unit."""
    counts = {'front': 0, 'main': 0, 'back': 0}
    cur = 'front'
    starts = {id(h.el): h.matter for h in headings if h.role in ('part', 'chapter') and h.el is not None}
    for d in book.docs:
        if book.is_cover_doc(d):
            continue
        for el in d.blocks():
            cur = starts.get(id(el), cur)
            counts[cur] += words(el.get_text(' '))
    total = counts['main'] + counts['back']
    share = round(counts['back'] / total, 3) if total else 0.0
    return counts, share


def ncx_entries(headings, id_file, base=None):
    """(label, href, children) trees for the NCX."""
    def href(h):
        f = id_file.get(h.id)
        return f'{f}#{h.id}' if f else None
    roots = []
    stack = []
    for h in headings:
        node = (h.toc_label, href(h), [])
        if node[1] is None:
            continue
        while stack and stack[-1][0] >= h.depth:
            stack.pop()
        (stack[-1][1][2] if stack else roots).append(node)
        stack.append((h.depth, node))
    return roots
