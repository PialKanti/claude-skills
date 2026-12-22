"""Shared helpers for the pdf-to-azw3 scripts.

- norm(): the one text normaliser used for every heading/contents comparison
- split_label(), is_label(), classify(): chapter labels and front/main/back matter
- Book: an unzipped EPUB as one spine-ordered sequence of blocks across files,
  with its OPF (manifest, spine, guide) and NCX, and a rechunk() that rewrites
  the body as one file per chapter.
"""
import copy
import os
import re
import unicodedata
import warnings
from urllib.parse import unquote

from bs4 import BeautifulSoup, NavigableString, Tag, XMLParsedAsHTMLWarning
from lxml import etree

warnings.filterwarnings('ignore', category=XMLParsedAsHTMLWarning)

# ------------------------------------------------------------------ normaliser
_SUPERSCRIPTS = '\u00b9\u00b2\u00b3\u2070\u2071\u2074-\u209f'
_FOOTNOTE = re.compile(rf'(?:[{_SUPERSCRIPTS}]+|(?<=[^\W\d_\)”"’\'!?])\d{{1,3}}|(?<=[\)”"’\'!?])\d{{1,3}})\s*$')
_QUOTES = str.maketrans({c: "'" for c in '‘’‚‛′`´'} | {c: '"' for c in '“”„‟″«»'})
_DASHES = re.compile('[\u2010-\u2015\u2212\ufe58\ufe63\uff0d]')


def clean_space(s):
    return re.sub(r'\s+', ' ', (s or '').replace('\u00a0', ' ')).strip()


def norm(s):
    """Normalise text for comparing headings with contents labels.

    Casefolds; unifies ellipses, quotes, dashes and whitespace; strips a
    trailing footnote marker; drops everything that isn't a letter or digit.
    """
    s = clean_space(s)
    s = _FOOTNOTE.sub('', s)
    s = unicodedata.normalize('NFKC', s).translate(_QUOTES)
    s = _DASHES.sub('-', s).replace('…', '...')
    s = re.sub(r'\.\s*\.\s*\.', '...', s)
    s = s.casefold()
    return re.sub(r'[\W_]+', '', s)


# ------------------------------------------------------------------ labels
_UNITS = 'one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen ' \
         'sixteen seventeen eighteen nineteen'.split()
_TENS = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()
_ORD = 'first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth'.split()
NUMWORD = r'(?:(?:%s)(?:[\s-](?:%s))?|%s|%s)' % ('|'.join(_TENS), '|'.join(_UNITS[:9]), '|'.join(_UNITS),
                                                  '|'.join(_ORD))
ROMAN = r'(?=[ivxlcdm]+\b)m{0,3}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})'
NUM = rf'(?:\d{{1,4}}|{ROMAN}|{NUMWORD})'
UNIT_WORDS = r'chapter|ch\.|part|book|section|stave|canto|volume|vol\.|act|letter|episode|lesson|unit|day'
NUMBERED = rf'(?:{UNIT_WORDS})\s+{NUM}'
MAIN_NAMES = r'prologue|epilogue|introduction|afterword|conclusion|interlude|coda|postscript|overture|finale'
FRONT_NAMES = (r'contents|table of contents|foreword|preface|dedication|epigraph|copyright|praise(?: for .+)?|'
               r'title page|half title|frontispiece|author[’\']?s note|a note (?:on|from) .+|list of (?:figures|'
               r'illustrations|tables|maps)|abbreviations|maps?|cast of characters|dramatis person(?:ae|æ)')
BACK_NAMES = (r'acknowledge?ments?|notes(?: and sources| on sources)?|endnotes|footnotes|references|'
              r'(?:selected |select )?bibliography|further reading|works cited|sources|glossary|index|'
              r'about the authors?|about the illustrators?|also by .+|other books by .+|by the same author|'
              r'appendix(?:es|ices)?(?:\s+[a-z0-9]{1,4})?(?:[:.\-–—]\s*.+)?|credits|permissions|'
              r'illustration credits|photo(?:graph)? credits|reading group guide|discussion questions|'
              r'colophon')
_LABEL_ONLY = re.compile(rf'^(?:{NUMBERED}|{MAIN_NAMES}|{FRONT_NAMES}|{BACK_NAMES})\s*[.:]?$', re.I)
_LABEL_TITLE = re.compile(
    rf'^(?P<label>{NUMBERED}|{MAIN_NAMES}|{ROMAN}\.|\d{{1,3}}\.)(?:\s*[:.\-–—]\s*|\s+)(?P<title>\S.*)$', re.I)
_BARE_NUM = re.compile(rf'^(?:\d{{1,3}}|{ROMAN})\.?$', re.I)


def is_label(text, allow_bare_number=False):
    """True if the whole text is a chapter-style label: 'Chapter 4', 'PART ONE', 'Prologue', 'Index'…"""
    t = clean_space(text)
    if not t or len(t) > 80:
        return False
    if _LABEL_ONLY.match(t):
        return True
    return allow_bare_number and bool(_BARE_NUM.match(t))


def is_bare_number(text):
    t = clean_space(text)
    return bool(_BARE_NUM.match(t)) if t else False


def split_label(text):
    """'CHAPTER 4: Title' -> ('CHAPTER 4', 'Title'); 'CHAPTER 4' -> ('CHAPTER 4', None);
    'Title' -> (None, 'Title')."""
    t = clean_space(text)
    if _LABEL_ONLY.match(t) or _BARE_NUM.match(t):
        return t.rstrip(':.'), None
    m = _LABEL_TITLE.match(t)
    if m and not (re.match(r'^\d', m.group('label')) and len(m.group('title')) > 120):
        lab = m.group('label').rstrip('.')
        title = m.group('title').strip()
        # 'Introduction to Birds' is a title, not label 'Introduction' + 'to Birds'
        if re.match(rf'^(?:{MAIN_NAMES})$', lab, re.I) and not re.match(r'^[:.\-–—]', t[len(lab):].lstrip()) \
                and title[:1].islower():
            return None, t
        return lab, title
    return None, t


_EMBEDDED = re.compile(rf'\b(?:{UNIT_WORDS})\s*{NUM}\b\.?', re.I)
_CHAPTER_WORD = re.compile(rf'^(?:{NUMBERED}|{MAIN_NAMES})\s*[.:]?$', re.I)


def embedded_label(text):
    """'He rode a black horse. CHAPTER III.' -> 'CHAPTER III.'"""
    m = None
    for m in _EMBEDDED.finditer(clean_space(text)):
        pass
    return m.group(0) if m else None


def is_chapter_label(text):
    """A numbered unit label or a main-text name ('Chapter 3', 'Stave One', 'Prologue'),
    not a front/back-matter name."""
    return bool(_CHAPTER_WORD.match(clean_space(text)))


def number_value(tok):
    """'4' / 'IV' / 'Four' / 'twenty-one' / 'fourth' -> 4 / 4 / 4 / 21 / 4, else None."""
    t = clean_space(tok).lower().rstrip('.')
    if t.isdigit():
        return int(t)
    if re.fullmatch(ROMAN, t) and t:
        vals = {'i': 1, 'v': 5, 'x': 10, 'l': 50, 'c': 100, 'd': 500, 'm': 1000}
        total = 0
        for k, ch in enumerate(t):
            v = vals[ch]
            total += -v if k + 1 < len(t) and vals[t[k + 1]] > v else v
        return total
    parts = re.split(r'[\s-]+', t)
    words_ = {w: i + 1 for i, w in enumerate(_UNITS)} | {w: i + 1 for i, w in enumerate(_ORD)}
    tens = {w: 20 + 10 * i for i, w in enumerate(_TENS)}
    if len(parts) == 1:
        return words_.get(parts[0], tens.get(parts[0]))
    if len(parts) == 2 and parts[0] in tens and parts[1] in words_:
        return tens[parts[0]] + words_[parts[1]]
    return None


def label_key(text):
    """A comparison key that ignores how a label's number is written:
    'STAVE I', 'Stave One.' and 'stave 1' all give 'stave#1'. '' when text has no numbered label."""
    lab, title = split_label(text)
    m = re.match(rf'^({UNIT_WORDS})\s+({NUM})$', lab or '', re.I)
    if not m:
        return ''
    v = number_value(m.group(2))
    if v is None:
        return ''
    return f'{m.group(1).lower().rstrip(".")}#{v}' + (f'|{norm(title)}' if title else '')


def is_part_label(text):
    lab, _ = split_label(text)
    return bool(lab and re.match(r'^(?:part|book|volume|vol\.)\s', lab, re.I))


def classify(text):
    """'front', 'back' or 'main' for a chapter-level heading (label and/or title)."""
    t = clean_space(text)
    lab, title = split_label(t)
    whole = re.sub(r'^\W+|\W+$', '', t)
    if re.match(rf'^(?:{BACK_NAMES})$', whole, re.I) or (lab and re.match(r'^appendix', lab, re.I)):
        return 'back'
    if re.match(rf'^(?:{FRONT_NAMES})$', whole, re.I):
        return 'front'
    return 'main'


def words(s):
    return len(re.findall(r"\w+(?:['’]\w+)?", s or ''))


# ------------------------------------------------------------------ book model
OPF_NS = 'http://www.idpf.org/2007/opf'
NCX_NS = 'http://www.daisy.org/z3986/2005/ncx/'
BLOCK_TAGS = {'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'div', 'ul', 'ol', 'table', 'blockquote', 'pre', 'hr',
              'img', 'svg', 'dl', 'figure'}
HEADINGS = ('h1', 'h2', 'h3', 'h4', 'h5', 'h6')
XHTML = ('application/xhtml+xml', 'text/html')


class NavPoint:
    def __init__(self, label, src, depth, parent=None):
        self.label, self.src, self.depth, self.parent = label, src, depth, parent
        self.children = []

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def __repr__(self):
        return f'NavPoint({self.label!r}, {self.src!r}, depth={self.depth})'


class Block:
    """A top-level block element (p, h2, div…) and the spine file it is in."""
    __slots__ = ('doc', 'el')

    def __init__(self, doc, el):
        self.doc, self.el = doc, el

    @property
    def text(self):
        return clean_space(self.el.get_text())

    def __repr__(self):
        return f'<{self.el.name} {self.text[:40]!r} in {self.doc.href}>'


class Doc:
    def __init__(self, book, item_id, href):
        self.book, self.id, self.href = book, item_id, href
        self.path = os.path.join(book.opf_dir, unquote(href))
        with open(self.path, encoding='utf-8', errors='replace') as f:
            self.soup = BeautifulSoup(f.read(), 'lxml')

    @property
    def body(self):
        return self.soup.body

    def blocks(self):
        if self.body is None:
            return []
        return list(_block_children(self.body))

    def save(self, language=None):
        soup = self.soup
        if soup.html is not None and language:
            soup.html['lang'] = language
            soup.html['xml:lang'] = language
        for c in soup.find_all(string=lambda t: t.__class__.__name__ == 'Comment' and t.strip().startswith('?xml')):
            c.extract()
        out = str(soup)
        out = re.sub(r'^\s*<\?xml[^>]*\?>\s*', '', out)
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write("<?xml version='1.0' encoding='utf-8'?>\n" + out)


def _block_children(parent):
    """Top-level blocks; wrapper divs that only hold other blocks are looked through."""
    for ch in list(parent.children):
        if not isinstance(ch, Tag):
            continue
        if ch.name == 'div' and not ch.get('id') and any(isinstance(c, Tag) and c.name in BLOCK_TAGS
                                                         for c in ch.children) \
                and not ch.find('img', recursive=False):
            yield from _block_children(ch)
        else:
            yield ch


class Book:
    def __init__(self, folder):
        self.folder = folder
        container = etree.parse(os.path.join(folder, 'META-INF', 'container.xml'))
        rel = container.xpath('//*[local-name()="rootfile"]/@full-path')[0]
        self.opf_path = os.path.join(folder, rel)
        self.opf_dir = os.path.dirname(self.opf_path)
        self.opf = etree.parse(self.opf_path, etree.XMLParser(remove_blank_text=True))
        self.manifest = {}   # id -> (href, media-type)
        for it in self._x('//opf:manifest/opf:item'):
            self.manifest[it.get('id')] = (it.get('href'), it.get('media-type'))
        self.spine = [ir.get('idref') for ir in self._x('//opf:spine/opf:itemref')]
        ncx_id = (self._x('//opf:spine') or [None])[0]
        ncx_id = ncx_id.get('toc') if ncx_id is not None else None
        ncx_href = self.manifest.get(ncx_id, (None,))[0] if ncx_id else None
        if not ncx_href:
            ncx_href = next((h for h, m in self.manifest.values() if m == 'application/x-dtbncx+xml'), None)
        self.ncx_href = ncx_href
        self.ncx_path = os.path.join(self.opf_dir, unquote(ncx_href)) if ncx_href else None
        self.toc = self._read_ncx() if self.ncx_path and os.path.exists(self.ncx_path) else []
        self.docs = []
        for idref in self.spine:
            href, mt = self.manifest.get(idref, (None, None))
            if href and mt in XHTML and os.path.exists(os.path.join(self.opf_dir, unquote(href))):
                self.docs.append(Doc(self, idref, href))
        self.doc_by_href = {d.href: d for d in self.docs}

    def _x(self, path, node=None):
        return (node if node is not None else self.opf).xpath(path, namespaces={'opf': OPF_NS})

    # ---------------------------------------------------------------- NCX
    def _read_ncx(self):
        tree = etree.parse(self.ncx_path)
        ns = {'n': NCX_NS}

        def walk(el, depth, parent):
            out = []
            for np_ in el.xpath('n:navPoint', namespaces=ns):
                label = clean_space(''.join(np_.xpath('n:navLabel/n:text//text()', namespaces=ns)))
                src = (np_.xpath('n:content/@src', namespaces=ns) or [''])[0]
                p = NavPoint(label, unquote(src), depth, parent)
                p.children = walk(np_, depth + 1, p)
                out.append(p)
            return out
        nm = tree.xpath('//n:navMap', namespaces=ns)
        return walk(nm[0], 1, None) if nm else []

    def toc_points(self):
        return [p for top in self.toc for p in top.walk()]

    def write_ncx(self, entries, title):
        """entries: list of (label, href, children) trees."""
        if not self.ncx_href:
            self.ncx_href = 'toc.ncx'
            self.ncx_path = os.path.join(self.opf_dir, 'toc.ncx')
            man = self._x('//opf:manifest')[0]
            etree.SubElement(man, f'{{{OPF_NS}}}item', id='ncx', href='toc.ncx',
                             attrib={'media-type': 'application/x-dtbncx+xml'})
            self._x('//opf:spine')[0].set('toc', 'ncx')
        uid = (self._x('//*[local-name()="identifier"]/text()') or ['book'])[0]
        counter = [0]

        def depth(es):
            return 1 + max((depth(c) for _, _, c in es), default=0) if es else 0

        def emit(es, indent):
            out = []
            for label, href, kids in es:
                counter[0] += 1
                n = counter[0]
                pad = '  ' * indent
                out.append(f'{pad}<navPoint id="np{n}" playOrder="{n}">\n{pad}  <navLabel><text>{_esc(label)}'
                           f'</text></navLabel>\n{pad}  <content src="{_esc(href)}"/>')
                out += emit(kids, indent + 1)
                out.append(f'{pad}</navPoint>')
            return out
        body = '\n'.join(emit(entries, 2))
        xml = (f"<?xml version='1.0' encoding='utf-8'?>\n<ncx xmlns=\"{NCX_NS}\" version=\"2005-1\">\n"
               f'  <head>\n    <meta name="dtb:uid" content="{_esc(uid)}"/>\n'
               f'    <meta name="dtb:depth" content="{max(1, depth(entries))}"/>\n'
               '    <meta name="dtb:totalPageCount" content="0"/>\n    <meta name="dtb:maxPageNumber" content="0"/>\n'
               f'  </head>\n  <docTitle><text>{_esc(title)}</text></docTitle>\n  <navMap>\n{body}\n  </navMap>\n</ncx>\n')
        with open(self.ncx_path, 'w', encoding='utf-8') as f:
            f.write(xml)

    # ---------------------------------------------------------------- blocks
    def blocks(self):
        """Every top-level block of every spine document, in reading order."""
        return [Block(d, el) for d in self.docs for el in d.blocks()]

    def title(self):
        return (self._x('//*[local-name()="title"]/text()') or ['Book'])[0]

    def is_cover_doc(self, doc):
        refs = self._x('//opf:guide/opf:reference[@type="cover"]/@href')
        if any(r.split('#')[0] == doc.href for r in refs):
            return True
        return doc.body is not None and not clean_space(doc.body.get_text()) and \
            doc is self.docs[0] and bool(doc.body.find(['img', 'svg', 'image']))

    def set_guide(self, gtype, href, title):
        guide = (self._x('//opf:guide') or [None])[0]
        if guide is None:
            guide = etree.SubElement(self._x('/opf:package')[0], f'{{{OPF_NS}}}guide')
        for r in self._x(f'opf:reference[@type="{gtype}"]', guide):
            guide.remove(r)
        etree.SubElement(guide, f'{{{OPF_NS}}}reference', type=gtype, title=title, href=href)

    # ---------------------------------------------------------------- rechunk
    def rechunk(self, start_tags=('h1', 'h2'), prefix='c'):
        """Rewrite the body docs as one file per unit: every block in `start_tags` starts
        a new file. Blocks move in reading order; manifest, spine, guide, NCX targets and
        every internal href follow them. Files left empty disappear."""
        content = [d for d in self.docs if not self.is_cover_doc(d)]
        if not content:
            return
        template = content[0]
        seq = [(d, el) for d in content for el in d.blocks()]
        groups = [[]]
        for d, el in seq:
            if el.name in start_tags and any(_has_content(e) for _, e in groups[-1]):
                groups.append([])
            groups[-1].append((d, el))
        groups = [g for g in groups if g]
        base_dir = os.path.dirname(template.href)
        new_docs, id_file, first_file_of = [], {}, {}
        used = set(self.manifest) | {h for h, _ in self.manifest.values()}
        for k, g in enumerate(groups, 1):
            name = f'{prefix}{k:04d}.html'
            while name in used or (base_dir and f'{base_dir}/{name}' in used):
                name = 'x' + name
            href = f'{base_dir}/{name}' if base_dir else name
            soup = BeautifulSoup(str(template.soup), 'lxml')
            body = soup.body
            body.clear()
            for d, el in g:
                first_file_of.setdefault(d.href, href)
                body.append(copy.copy(el))
            for tag in body.find_all(id=True):
                id_file.setdefault(tag['id'], href)
            new_docs.append((href, soup))
        for d in content:
            first_file_of.setdefault(d.href, new_docs[0][0])

        def retarget(h, from_dir=base_dir):
            if not h or re.match(r'^[a-z]+:', h):
                return h
            path, _, frag = h.partition('#')
            if frag and frag in id_file:
                return f'{_rel(id_file[frag], from_dir)}#{frag}'
            full = os.path.normpath(os.path.join(from_dir, unquote(path))).replace(os.sep, '/') if path else None
            if full in first_file_of:
                return _rel(first_file_of[full], from_dir) + (f'#{frag}' if frag else '')
            return h
        # internal links
        for href, soup in new_docs:
            for a in soup.find_all('a', href=True):
                if a['href'].startswith('#') and a['href'][1:] in id_file:
                    a['href'] = _rel(id_file[a['href'][1:]], base_dir) + a['href']
                else:
                    a['href'] = retarget(a['href'])
        # drop the old files and items
        old_ids = {d.id for d in content}
        for d in content:
            try:
                os.remove(d.path)
            except OSError:
                pass
        man = self._x('//opf:manifest')[0]
        for it in self._x('opf:item', man):
            if it.get('id') in old_ids:
                man.remove(it)
        spine = self._x('//opf:spine')[0]
        first_pos = None
        for k, ir in enumerate(self._x('opf:itemref', spine)):
            if ir.get('idref') in old_ids:
                first_pos = k if first_pos is None else first_pos
                spine.remove(ir)
        first_pos = first_pos if first_pos is not None else len(spine)
        self.docs = [d for d in self.docs if d.id not in old_ids]
        for k, (href, soup) in enumerate(new_docs):
            iid = f'{prefix}{k + 1:04d}'
            while iid in self.manifest:
                iid = 'x' + iid
            etree.SubElement(man, f'{{{OPF_NS}}}item', id=iid, href=href,
                             attrib={'media-type': 'application/xhtml+xml'})
            self.manifest[iid] = (href, 'application/xhtml+xml')
            ir = etree.Element(f'{{{OPF_NS}}}itemref', idref=iid)
            spine.insert(first_pos + k, ir)
            path = os.path.join(self.opf_dir, href)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(str(soup))
            d = Doc(self, iid, href)
            self.docs.append(d)
        for iid in old_ids:
            self.manifest.pop(iid, None)
        self.spine = [ir.get('idref') for ir in self._x('//opf:spine/opf:itemref')]
        order = {iid: k for k, iid in enumerate(self.spine)}
        self.docs.sort(key=lambda d: order.get(d.id, 1e9))
        self.doc_by_href = {d.href: d for d in self.docs}
        for r in self._x('//opf:guide/opf:reference'):
            r.set('href', retarget(r.get('href')))
        ncx_dir = os.path.dirname(self.ncx_href or '')
        for p in self.toc_points():
            p.src = retarget(p.src, ncx_dir) if ncx_dir == base_dir else p.src
        return id_file

    def save_opf(self):
        self.opf.write(self.opf_path, xml_declaration=True, encoding='utf-8', pretty_print=True)

    def save(self, language=None):
        for d in self.docs:
            d.save(language)
        self.save_opf()


def _has_content(el):
    return bool(clean_space(el.get_text())) or el.find(['img', 'svg', 'image']) is not None or el.name in ('img',)


def _rel(target, from_dir):
    return os.path.relpath(target, from_dir or '.').replace(os.sep, '/') if from_dir else target


def _esc(s):
    return (s or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


# ------------------------------------------------------------------ element text surgery
def text_nodes(el):
    return [n for n in el.descendants if isinstance(n, NavigableString) and n.__class__.__name__ == 'NavigableString']


def split_element(el, index):
    """Split a block at character `index` of its get_text(). Returns (head, tail); head is `el`
    (keeping its id), tail is a new sibling inserted after it. Empty anchors stay with the head."""
    tail = copy.copy(el)
    _keep_range(el, 0, index, keep_empty=True)
    _keep_range(tail, index, None, keep_empty=False)
    if tail.get('id'):
        del tail['id']
    el.insert_after(tail)
    return el, tail


def _keep_range(el, start, end, keep_empty):
    pos = 0
    for node in list(el.descendants):
        if isinstance(node, NavigableString) and node.__class__.__name__ == 'NavigableString':
            s = str(node)
            a, b = pos, pos + len(s)
            pos = b
            lo = max(start, a) - a
            hi = (min(end, b) if end is not None else b) - a
            node.replace_with(s[lo:hi] if hi > lo else '')
    for t in list(el.find_all(True)):
        if getattr(t, 'decomposed', False):
            continue
        if not t.get_text() and t.name not in ('img', 'br', 'svg', 'image'):
            if t.get('id') and keep_empty:
                continue
            if not t.find(['img', 'svg', 'image']):
                t.decompose()


def strip_text(el, lead=0, trail=0):
    """Remove `lead` characters from the start and `trail` from the end of el's text."""
    n = len(el.get_text())
    _keep_range_inplace(el, lead, n - trail)


def _keep_range_inplace(el, start, end):
    pos = 0
    for node in list(el.descendants):
        if isinstance(node, NavigableString) and node.__class__.__name__ == 'NavigableString':
            s = str(node)
            a, b = pos, pos + len(s)
            pos = b
            lo, hi = max(start, a) - a, min(end, b) - a
            node.replace_with(s[lo:hi] if hi > lo else '')


def norm_prefix_end(text, target):
    """Index in `text` just after the shortest prefix whose norm() equals `target`, or None."""
    if not target:
        return None
    for i in range(len(text)):
        acc_n = norm(text[:i + 1])
        if acc_n == target:
            # extend over trailing punctuation/space that norm() ignores, but stop before the next word
            j = i + 1
            while j < len(text) and not text[j].isalnum() and text[j] not in '“‘"\'(':
                j += 1
            return j
        if len(acc_n) > len(target) or not target.startswith(acc_n):
            return None
    return None
