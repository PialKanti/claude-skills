"""Typographic layout of a PDF, read with poppler's `pdftohtml -xml`.

calibre's PDF input keeps almost no font information (every block becomes a
plain <p>, with <b>/<i> at most), so heading detection reads the PDF itself:
for every line, its page, font size, boldness, centring and position.

  Layout(pdf).runs          display runs: lines in a larger or bold font (run.emph),
                            or short centred lines, joined when they continue each
                            other (multi-line titles)
  Layout(pdf).furniture     per page: page numbers and running heads/feet
  Layout(pdf).body_size     the font size most of the text is set in
"""
import collections
import re
import subprocess

from lxml import etree

from booklib import clean_space, norm

MARGIN = 0.085      # top/bottom share of the page where headers and footers live


class Line:
    __slots__ = ('page', 'top', 'left', 'width', 'height', 'size', 'bold', 'italic', 'text', 'centred',
                 'zone')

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
    def __init__(self, pdf=None, xml=None):
        data = xml if xml is not None else _pdftohtml(pdf)
        root = etree.fromstring(data, etree.XMLParser(recover=True, huge_tree=True)) if data else None
        self.pages = {}          # page number -> [Line]
        self.page_size = {}
        fonts = {}
        if root is None:
            self.body_size, self.runs, self.furniture = 0, [], {}
            return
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
        self.furniture = self._find_furniture()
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
            mid = ln.left + ln.width / 2
            ln.centred = (abs(mid - W / 2) < 0.04 * W and ln.width < 0.8 * (area_r - area_l)
                          and ln.left > area_l + 0.05 * W)
            ln.zone = 'head' if ln.top < MARGIN * H else 'foot' if ln.top + ln.height > (1 - MARGIN) * H else 'body'
            out.append(ln)
        out.sort(key=lambda l: l.top)
        return out

    # -------------------------------------------------------------- furniture
    def _find_furniture(self):
        """Page numbers and running heads/feet: short margin lines that are numbers,
        or whose text (numbers removed) recurs on several pages."""
        furn = collections.defaultdict(set)
        recurring = collections.Counter()
        for num, lines in self.pages.items():
            for ln in lines:
                if ln.zone != 'body' and len(ln.text) < 120:
                    recurring[_skeleton(ln.text)] += 1
        npages = max(1, len(self.pages))
        for num, lines in self.pages.items():
            for ln in lines:
                if ln.zone == 'body' or len(ln.text) >= 120:
                    continue
                sk = _skeleton(ln.text)
                if re.fullmatch(r'[\divxlcdm]{1,6}', ln.text.strip().lower()) or \
                        (sk and recurring[sk] >= max(3, npages // 4)):
                    furn[num].add(ln.text)
        return dict(furn)

    def is_furniture(self, ln):
        return ln.text in self.furniture.get(ln.page, ())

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
