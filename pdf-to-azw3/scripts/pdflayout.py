"""Typographic layout of a PDF, read with poppler's `pdftohtml -xml`.

calibre's PDF input keeps almost no font information (every block becomes a
plain <p>, with <b>/<i> at most), so heading detection reads the PDF itself:
for every line, its page, font size, boldness, centring and position.

  Layout(pdf).runs          display runs: lines in a larger or bold font (run.emph),
                            or short centred lines, joined when they continue each
                            other (multi-line titles)
  Layout(pdf).furniture     per page: page numbers and running heads/feet
  Layout(pdf).outline       the PDF's own outline (bookmarks) as (label, page, children)
  Layout(pdf).body_size     the font size most of the text is set in
"""
import collections
import re
import subprocess

from lxml import etree

from booklib import clean_space, is_label, norm, number_value, split_label

MARGIN = 0.085      # top/bottom share of the page where headers and footers live
CONSECUTIVE = 3     # a margin line on this many consecutive pages is a running head
_NUMBER = re.compile(r'[\divxlcdm]{1,6}')
DISPLAY = 1.3       # type this much larger than body text is a heading, even in a margin


class Line:
    __slots__ = ('page', 'top', 'left', 'width', 'height', 'size', 'bold', 'italic', 'text', 'centred',
                 'zone', 'parts')

    def __repr__(self):
        return f'Line(p{self.page} {self.size}{"b" if self.bold else ""}{"c" if self.centred else ""} {self.text!r})'


class Run:
    """One or more consecutive lines set in the same display style."""
    __slots__ = ('page', 'lines', 'size', 'bold', 'centred', 'first_on_page', 'last_on_page', 'text', 'key',
                 'ratio', 'emph')

    def __repr__(self):
        return (f'Run(p{self.page} {self.size}{"b" if self.bold else ""}{"c" if self.centred else ""}'
                f'{" top" if self.first_on_page else ""} {self.text!r})')


def _pdftohtml(pdf):
    r = subprocess.run(['pdftohtml', '-xml', '-i', '-stdout', '-q', '-nodrm', pdf], capture_output=True)
    if r.returncode != 0 or not r.stdout.strip():
        r = subprocess.run(['pdftohtml', '-xml', '-i', '-stdout', '-q', pdf], capture_output=True)
    return r.stdout


class Layout:
    def __init__(self, pdf=None, xml=None, title=None):
        data = xml if xml is not None else _pdftohtml(pdf)
        root = etree.fromstring(data, etree.XMLParser(recover=True, huge_tree=True)) if data else None
        self.pages = {}          # page number -> [Line]
        self.page_size = {}
        self.outline = []
        self._furniture_ids = set()
        fonts = {}
        if root is None:
            self.body_size, self.runs, self.furniture = 0, [], {}
            return
        self.outline = [e for o in root.findall('outline') for e in _outline(o)]
        for pg in root.iter('page'):
            num = int(pg.get('number'))
            W, H = float(pg.get('width')), float(pg.get('height'))
            self.page_size[num] = (W, H)
            for fs in pg.iter('fontspec'):
                fonts[fs.get('id')] = (float(fs.get('size')), fs.get('family') or '')
            items = []
            for t in pg.iter('text'):
                txt = ''.join(t.itertext())
                if not txt.strip():
                    continue
                size, fam = fonts.get(t.get('font'), (0.0, ''))
                bold_txt = ''.join(''.join(b.itertext()) for b in t.iter('b'))
                ital_txt = ''.join(''.join(i.itertext()) for i in t.iter('i'))
                items.append(dict(top=float(t.get('top')), left=float(t.get('left')), width=float(t.get('width')),
                                  height=float(t.get('height')), size=size, text=txt,
                                  bold=('bold' in fam.lower() or 'black' in fam.lower() or
                                        clean_space(bold_txt) == clean_space(txt)),
                                  italic=('italic' in fam.lower() or clean_space(ital_txt) == clean_space(txt))))
            self.pages[num] = self._lines(num, items, W, H)
        sizes = collections.Counter()
        for lines in self.pages.values():
            for ln in lines:
                sizes[round(ln.size)] += len(ln.text)
        self.body_size = sizes.most_common(1)[0][0] if sizes else 0
        self.furniture = self._find_furniture(title)
        self.runs = self._runs()

    # -------------------------------------------------------------- lines
    def _lines(self, num, items, W, H):
        items.sort(key=lambda i: (round(i['top']), i['left']))
        rows = []
        for it in items:
            if rows and abs(rows[-1][0]['top'] - it['top']) <= max(2.0, 0.25 * it['height']):
                rows[-1].append(it)
            else:
                rows.append([it])
        # text area: the widest common left/right edges on the page
        lefts = [r[0]['left'] for r in rows]
        rights = [max(i['left'] + i['width'] for i in r) for r in rows]
        area_l = min(lefts) if lefts else 0
        area_r = max(rights) if rights else W
        out = []
        for r in rows:
            r.sort(key=lambda i: i['left'])
            ln = Line()
            ln.page, ln.top = num, min(i['top'] for i in r)
            ln.left = r[0]['left']
            ln.width = max(i['left'] + i['width'] for i in r) - ln.left
            ln.height = max(i['height'] for i in r)
            ln.size = max(i['size'] for i in r)
            ln.bold = all(i['bold'] for i in r)
            ln.italic = all(i['italic'] for i in r)
            ln.text = clean_space(' '.join(i['text'] for i in r))
            ln.parts = [clean_space(i['text']) for i in r]      # "12" and "THE SALT ROAD" apart on one line
            mid = ln.left + ln.width / 2
            ln.centred = (abs(mid - W / 2) < 0.04 * W and ln.width < 0.8 * (area_r - area_l)
                          and ln.left > area_l + 0.05 * W)
            ln.zone = 'head' if ln.top < MARGIN * H else 'foot' if ln.top + ln.height > (1 - MARGIN) * H else 'body'
            out.append(ln)
        out.sort(key=lambda l: l.top)
        return out

    # -------------------------------------------------------------- furniture
    def _find_furniture(self, title=None):
        """Page numbers and running heads/feet: short lines in a page margin that
          - are a number, or
          - recur on CONSECUTIVE pages in a row (every second page counts, for heads
            that alternate between left and right pages), or on a quarter of all pages, or
          - repeat a heading of the book: an outline label, a heading set in the body
            of a page, or the book's title. This catches a chapter's or section's
            running head that is printed on one or two pages only.
        A chapter opener can itself be printed in the margin zone. It is told apart by its
        larger type, or because it is the heading its outline entry points at."""
        margin = [ln for lines in self.pages.values() for ln in lines if ln.zone != 'body' and len(ln.text) < 120]
        bs = self.body_size or 1
        by_key = collections.defaultdict(list)
        for ln in margin:
            by_key[_head_key(ln.text)].append(ln)
        found = []
        for key, lns in by_key.items():
            # the size this text usually has in the margin; a larger copy is the heading itself
            usual = collections.Counter(ln.size for ln in lns).most_common(1)[0][0]
            same = [ln for ln in lns if ln.size < 1.25 * usual]
            if key and _recurs(sorted({ln.page for ln in same}), len(self.pages)):
                found += same
        headings = self._heading_sizes()
        targets = self._outline_targets()
        titles = {norm(t) for t in (title, (title or '').split(':')[0]) if len(norm(t)) > 1}
        # page numbers run with the pages; a chapter number printed in the margin zone doesn't
        numbers = {id(ln): number_value(ln.text) for ln in margin if _NUMBER.fullmatch(ln.text.strip().lower())}
        offsets = collections.Counter(numbers[id(ln)] - ln.page for ln in margin if numbers.get(id(ln)) is not None)
        for ln in margin:
            display = ln.size >= DISPLAY * bs
            if id(ln) in numbers:
                n = numbers[id(ln)]
                if not display or (n is not None and offsets[n - ln.page] >= CONSECUTIVE):
                    found.append(ln)
                continue
            if display or not self._set_apart(ln):
                continue
            for key in {norm(ln.text), _skeleton(ln.text)}:
                if len(key) < 2:
                    continue
                if key in targets:
                    if not self._is_target(ln, key, targets[key]):
                        found.append(ln)
                elif any(ln.size < size or (ln.size == size and bold and not ln.bold)
                         for size, bold in headings.get(key, ())):
                    found.append(ln)
                elif key in titles and not ln.bold:
                    found.append(ln)
        self._furniture_ids = {id(ln) for ln in found}
        furn = collections.defaultdict(set)
        for ln in found:
            furn[ln.page].add(ln.text)
        return dict(furn)

    def _heading_sizes(self):
        """norm(text) -> [(size, bold)] of the headings set in the body of a page."""
        out = collections.defaultdict(list)
        for r in self._runs():
            if r.emph and r.lines[0].zone == 'body':
                out[norm(r.text)].append((r.size, r.bold))
        return out

    def _outline_targets(self):
        """norm(label, or its number or title part) -> the pages its outline entries point at."""
        out = collections.defaultdict(set)

        def walk(entries):
            for label, page, kids in entries:
                for part in (label,) + split_label(label):
                    if part and len(norm(part)) > 1:
                        out[norm(part)].add(page)
                walk(kids)
        walk(self.outline)
        return out

    def _is_target(self, ln, key, pages):
        """Is this margin line the heading an outline entry points at (not a copy of it)?"""
        def copies(page):
            return [o for o in self.pages.get(page, ()) if norm(o.text) == key]
        if ln.page in pages:
            others = [o for o in copies(ln.page) if o is not ln]
            return not any(o.zone == 'body' or o.size > ln.size for o in others)
        # an entry can point at a page holding only the label, with the title on the next page
        return ln.page - 1 in pages and not copies(ln.page - 1)

    def _set_apart(self, ln):
        """Running heads are separated from the text; the first line of a page's text is not."""
        gaps = [o.top - (ln.top + ln.height) if ln.zone == 'head' else ln.top - (o.top + o.height)
                for o in self.pages[ln.page] if o.zone != ln.zone or o.top != ln.top]
        gaps = [g for g in gaps if g > -0.5 * ln.height]
        return not gaps or min(gaps) >= 0.7 * ln.height

    def is_furniture(self, ln):
        return id(ln) in self._furniture_ids

    # -------------------------------------------------------------- display runs
    def _runs(self):
        bs = self.body_size or 1
        runs = []
        for num, lines in sorted(self.pages.items()):
            body = [ln for ln in lines if not self.is_furniture(ln)]
            caps = {id(ln) for ln in body if _drop_cap(ln, body)}
            body = [ln for ln in body if id(ln) not in caps]
            cur = None
            for k, ln in enumerate(body):
                # larger or bold type; or a short centred line (a title set in body type)
                emph = ln.size >= bs * 1.12 or ln.bold
                display = emph or (ln.centred and len(ln.text) <= 120)
                # a wide line can't look centred, so centring isn't part of the style key
                style = (round(ln.size, 1), ln.bold)
                if cur and display and cur.key == style and ln.top - (cur.lines[-1].top + cur.lines[-1].height) \
                        < 1.2 * ln.size:
                    cur.lines.append(ln)
                    cur.text = clean_space(cur.text + ' ' + ln.text)
                    cur.centred = cur.centred or ln.centred
                    cur.last_on_page = k == len(body) - 1
                    continue
                if display:
                    cur = Run()
                    cur.page, cur.lines, cur.size, cur.bold, cur.centred = num, [ln], ln.size, ln.bold, ln.centred
                    cur.first_on_page, cur.last_on_page = k == 0, k == len(body) - 1
                    cur.text, cur.key, cur.ratio = ln.text, style, ln.size / bs
                    cur.emph = emph
                    runs.append(cur)
                else:
                    cur = None
        # a run longer than a heading is text set in a larger or bold font, not a heading
        return [r for r in runs if len(r.text) <= 250]

    def runs_on(self, page):
        return [r for r in self.runs if r.page == page]

    def page_furniture(self, page):
        return self.furniture.get(page, set())


def _outline(el):
    """pdftohtml's <outline> (an <item page="N"> list, children in a nested <outline> after
    their item) as (label, page, children)."""
    out = []
    for ch in el:
        if ch.tag == 'item':
            page = ch.get('page')
            out.append((clean_space(''.join(ch.itertext())), int(page) if page else None, []))
        elif ch.tag == 'outline':
            (out[-1][2] if out else out).extend(_outline(ch))
    return out


def _recurs(pages, npages):
    if len(pages) >= max(CONSECUTIVE, npages // 4):
        return True
    windows = (pages[i:i + CONSECUTIVE] for i in range(len(pages) - CONSECUTIVE + 1))
    return any(all(b - a <= 2 for a, b in zip(w, w[1:])) for w in windows)


def _drop_cap(ln, lines):
    """An initial letter set large beside the first lines of a paragraph: one or two
    characters, with smaller text starting to its right within its height."""
    core = re.sub(r'[\W_]', '', ln.text)
    if not core or len(core) > 2 or core.isdigit():
        return False
    for o in lines:
        if o is ln or o.size >= ln.size:
            continue
        if ln.top - 2 <= o.top < ln.top + ln.height and o.left >= ln.left + ln.width - 3 and \
                o.left - (ln.left + ln.width) < 3 * ln.size:
            return True
    return False


def _skeleton(text):
    """Running-head key: the text without numbers ('12 THE SALT ROAD' -> 'thesaltroad')."""
    return norm(re.sub(r'\d+', '', text))


def _head_key(text):
    """What makes two margin lines the same running head. A label keeps its number, so
    'Chapter 1', 'Chapter 2' and 'Chapter 3' at the top of short chapters are three lines."""
    return norm(text) if is_label(text) else _skeleton(text)


def match_run(runs, text):
    """The run whose normalised text equals, or starts, `text`. Returns (run, 'exact'|'prefix') or (None, None)."""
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
        if n.startswith(rn) and (best is None or len(rn) > len(norm(best.text))):
            best = r
    return (best, 'prefix') if best else (None, None)
