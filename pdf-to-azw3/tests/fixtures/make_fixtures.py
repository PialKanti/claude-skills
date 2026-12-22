#!/usr/bin/env python3
"""Build the test PDFs: short original books, each with a different layout.

  python3 make_fixtures.py [out_dir]       (needs reportlab)

Every fixture is described by a spec (FIXTURES below). The same spec gives the
counts the end-to-end tests expect, so a layout and its expectations can't
drift apart. The text is generated from a fixed seed, so builds are repeatable.

Layouts covered:
  outline-nested     PDF outline (chapters > sections); "CHAPTER N" with the title
                     on the next page; printed contents; notes, bibliography, index
  no-outline-titles  no outline; title-only chapters; bold sections; 1-word and
                     very long headings; headings with ellipses and quotes
  roman-parts        outline with Parts > "CHAPTER IV" chapters; prologue, epilogue
  chapter-words      no outline; "Chapter One"; foreword, preface; printed contents
                     with dot leaders; appendix, about the author, also by
  number-only        no outline; chapters numbered "1", "2" only; footer page numbers
"""
import os
import random
import sys

from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

HERE = os.path.dirname(os.path.abspath(__file__))

ST = {
    'body': ParagraphStyle('body', fontName='Times-Roman', fontSize=11, leading=15, spaceAfter=7, firstLineIndent=12),
    'label': ParagraphStyle('label', fontName='Helvetica-Bold', fontSize=12, alignment=1, spaceBefore=50, spaceAfter=10),
    'ctitle': ParagraphStyle('ctitle', fontName='Times-Bold', fontSize=20, alignment=1, spaceAfter=24, leading=24),
    'bigtitle': ParagraphStyle('bigtitle', fontName='Times-Bold', fontSize=22, alignment=1, spaceBefore=60,
                               spaceAfter=28, leading=27),
    'number': ParagraphStyle('number', fontName='Times-Bold', fontSize=40, alignment=1, spaceBefore=70,
                             spaceAfter=30, leading=44),
    'part': ParagraphStyle('part', fontName='Helvetica-Bold', fontSize=16, alignment=1, spaceBefore=160, leading=22),
    'section': ParagraphStyle('section', fontName='Times-Bold', fontSize=12.5, spaceBefore=12, spaceAfter=6, leading=16),
    'toc': ParagraphStyle('toc', fontName='Times-Roman', fontSize=11, leading=17),
    'center': ParagraphStyle('center', fontName='Times-Italic', fontSize=12, alignment=1, spaceBefore=120),
    'title': ParagraphStyle('title', fontName='Times-Bold', fontSize=26, alignment=1, spaceBefore=140, leading=32),
    'author': ParagraphStyle('author', fontName='Times-Roman', fontSize=15, alignment=1, spaceBefore=20),
    'small': ParagraphStyle('small', fontName='Times-Roman', fontSize=9, leading=12, spaceAfter=4),
    'index': ParagraphStyle('index', fontName='Times-Roman', fontSize=9.5, leading=12),
}

NOUNS = ['harbour', 'ledger', 'lantern', 'ferry', 'orchard', 'market', 'bridge', 'map', 'kettle', 'letter',
         'storm', 'garden', 'archive', 'workshop', 'compass', 'winter', 'bell', 'road', 'window', 'tide']
VERBS = ['carried', 'measured', 'repaired', 'forgot', 'noticed', 'counted', 'followed', 'explained',
         'questioned', 'painted', 'traded', 'guarded', 'described', 'opened', 'mended']
ADJS = ['quiet', 'crooked', 'patient', 'early', 'salt-stained', 'narrow', 'borrowed', 'careful', 'restless',
        'familiar', 'unlikely', 'small', 'distant', 'heavy', 'bright']
PEOPLE = ['Mira', 'the ferryman', 'old Tamsin', 'the clerk', 'Joss', 'the baker', 'her brother', 'the surveyor']


def sentence(r):
    s = (f'{r.choice(PEOPLE)} {r.choice(VERBS)} the {r.choice(ADJS)} {r.choice(NOUNS)}'
         f' {r.choice(["before", "after", "while", "because", "until"])}'
         f' the {r.choice(NOUNS)} {r.choice(["was", "seemed", "had become"])} {r.choice(ADJS)}')
    if r.random() < 0.3:
        s += f', and nobody {r.choice(VERBS)} the {r.choice(NOUNS)} again'
    return s[0].upper() + s[1:] + '.'


def para(r, n=None):
    return ' '.join(sentence(r) for _ in range(n or r.randint(4, 8)))


class Doc(SimpleDocTemplate):
    """Adds a PDF outline entry for every flowable that carries `outline = (title, level)`."""

    def afterFlowable(self, fl):
        o = getattr(fl, 'outline', None)
        if o and self.use_outline:
            key = f'o{id(fl)}'
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(o[0], key, level=o[1], closed=False)


def P(text, style, outline=None):
    p = Paragraph(text, ST[style])
    if outline:
        p.outline = outline
    return p


# ---------------------------------------------------------------- specs
# A spec is a list of units. Each unit:
#   kind:     front | chapter | part | back
#   label:    printed label line ("CHAPTER 1", "Chapter One", "1", "PART ONE", "NOTES") or None
#   title:    printed title or None
#   style:    how the opener is printed: label+title | title-only | number | title-next-page | part
#   sections: list of section headings
#   body:     'text' (default), 'toc', 'notes', 'biblio', 'index', 'dedication', 'copyright', 'short'

def chapter(label, title, sections=(), style='label+title', paras=4, outline_label=None):
    return dict(kind='chapter', label=label, title=title, sections=list(sections), style=style, paras=paras,
                outline_label=outline_label)


def back(label, body='text', kind='back'):
    return dict(kind=kind, label=label, title=None, sections=[], style='label', body=body, paras=3)


FIXTURES = {
    'outline-nested': dict(
        outline=True, page_numbers=True,
        units=[
            dict(kind='front', body='title'),
            dict(kind='front', body='dedication'),
            dict(kind='front', label='CONTENTS', body='toc', style='label'),
            chapter('CHAPTER 1', 'The Salt Road', ['A ledger of tides', 'Nobody counts the gulls'],
                    style='title-next-page'),
            chapter('CHAPTER 2', 'Lanterns in the Archive', ['The clerk’s question', 'Paper weather',
                                                             'Why the bell was late']),
            chapter('CHAPTER 3', 'What the Ferry Carried', ['Crossing', 'The second crossing']),
            back('NOTES', 'notes'),
            back('BIBLIOGRAPHY', 'biblio'),
            back('INDEX', 'index'),
        ]),
    'no-outline-titles': dict(
        outline=False, page_numbers=True,
        units=[
            dict(kind='front', body='title'),
            dict(kind='front', body='copyright'),
            chapter(None, 'The Long Harbour', ['Tides', '“Not Yet,” She Said'], style='title-only'),
            chapter(None, 'Ash', ['Waiting . . . and Waiting', 'The Road Out'], style='title-only'),
            chapter(None, 'A Winter of Borrowed Lanterns', [
                'What the Surveyor Wrote in the Margin of the Third Map, Concerning the Narrow Road Between the '
                'Orchard and the Harbour, and Why Nobody in the Market Believed a Single Word of It Until the '
                'Spring Floods Came', 'Mending'], style='title-only'),
        ]),
    'roman-parts': dict(
        outline=True, page_numbers=True,
        units=[
            dict(kind='front', body='title'),
            chapter('PROLOGUE', None, [], style='label', paras=3),
            dict(kind='part', label='PART ONE', title='The Coast', style='part'),
            chapter('CHAPTER I', 'Salt and Iron', ['The first map']),
            chapter('CHAPTER II', 'A Patient Bridge', []),
            dict(kind='part', label='PART TWO', title='The Hills', style='part'),
            chapter('CHAPTER III', 'Orchard Weather', ['Frost', 'The late harvest']),
            chapter('CHAPTER IV', 'The Quiet Workshop', []),
            chapter('EPILOGUE', None, [], style='label', paras=3),
            back('ACKNOWLEDGMENTS', 'short'),
        ]),
    'chapter-words': dict(
        outline=False, page_numbers=True,
        units=[
            dict(kind='front', body='title'),
            dict(kind='front', label='CONTENTS', body='toc-dots', style='label'),
            dict(kind='front', label='FOREWORD', body='text', style='label', paras=3),
            dict(kind='front', label='PREFACE', body='text', style='label', paras=2),
            chapter('Chapter One', 'The Mapmaker’s Daughter', ['An unlikely compass']),
            chapter('Chapter Two', 'Kettles and Clocks', ['Counting the hours']),
            chapter('Chapter Three', 'The Restless Market', []),
            back('APPENDIX A', 'text'),
            back('ABOUT THE AUTHOR', 'short'),
            back('ALSO BY THE AUTHOR', 'alsoby'),
        ]),
    'number-only': dict(
        outline=False, page_numbers=True,
        units=[
            dict(kind='front', body='title'),
            chapter('1', None, [], style='number', paras=6),
            chapter('2', None, [], style='number', paras=6),
            chapter('3', None, [], style='number', paras=6),
            chapter('4', None, [], style='number', paras=5),
        ]),
}

for _spec in FIXTURES.values():
    for _u in _spec['units']:
        for _k, _v in dict(label=None, title=None, sections=[], style='label', body='text', paras=4).items():
            _u.setdefault(_k, _v)


def unit_label(u):
    """The contents/outline label for a unit, as a book would print it."""
    if u.get('outline_label'):
        return u['outline_label']
    if u['kind'] == 'part' or (u.get('label') and u.get('title')):
        return f"{u['label']}: {u['title']}"
    return u.get('label') or u.get('title')


def levels(units):
    """Outline level of each unit: chapters inside a Part are level 1, everything else level 0."""
    out, in_part = [], False
    for u in units:
        if u['kind'] == 'part':
            in_part = True
        elif u['kind'] == 'back' or u.get('label') in ('EPILOGUE',):
            in_part = False
        out.append(1 if in_part and u['kind'] == 'chapter' else 0)
    return out


def is_heading_unit(u):
    return u['kind'] != 'front' or bool(u.get('label'))


def expected(name):
    """Counts the converted book must have."""
    spec = FIXTURES[name]
    units = [u for u in spec['units'] if is_heading_unit(u)]
    chapters = [u for u in units if u['kind'] != 'part']
    return {
        'parts': sum(u['kind'] == 'part' for u in units),
        'chapters': len(chapters),
        'chapter_labels': [unit_label(u) for u in chapters],
        'sections': sum(len(u['sections']) for u in units),
        'section_labels': [s for u in units for s in u['sections']],
        'back_units': sum(u['kind'] == 'back' for u in units),
        'front_units': sum(u['kind'] == 'front' for u in units),
        'outline': spec['outline'],
        'outline_top': sum(1 for u, lv in zip(units, levels(units)) if lv == 0),
        'title_only': sum(u.get('style') == 'title-only' for u in units),
    }


def build(name, out_dir):
    spec = FIXTURES[name]
    r = random.Random(name)
    s = []
    title = name.replace('-', ' ').title()
    for u, lvl in zip(spec['units'], levels(spec['units'])):
        body = u.get('body', 'text')
        ol = (unit_label(u), lvl) if spec['outline'] else None
        if body == 'title':
            s += [P(title, 'title'), P('R. Q. Fixture', 'author'), PageBreak()]
            continue
        if body == 'dedication':
            s += [P('For the ferryman, who always waited', 'center'), PageBreak()]
            continue
        if body == 'copyright':
            s += [P('Copyright © 2026 R. Q. Fixture. All rights reserved.', 'small'),
                  P('First published as a test fixture. No part of this book is real.', 'small'), PageBreak()]
            continue
        st = u.get('style')
        if st == 'part':
            s += [P(u['label'], 'part', ol), P(u['title'], 'ctitle'), PageBreak()]
            continue
        if st == 'title-only':
            s.append(P(u['title'], 'bigtitle', ol))
        elif st == 'number':
            s.append(P(u['label'], 'number', ol))
        elif st == 'title-next-page':
            s += [P(u['label'], 'label', ol), PageBreak(), P(u['title'], 'ctitle')]
        else:
            s.append(P(u['label'], 'label', ol))
            if u['title']:
                s.append(P(u['title'], 'ctitle'))
            else:
                s.append(Spacer(1, 20))
        if body == 'toc':
            for x in spec['units']:
                if x['kind'] in ('chapter', 'back'):
                    s.append(P(unit_label(x), 'toc'))
                    for sec in x['sections']:
                        s.append(P('&nbsp;&nbsp;&nbsp;&nbsp;' + sec, 'toc'))
        elif body == 'toc-dots':
            for k, x in enumerate(u2 for u2 in spec['units'] if u2.get('label') and u2.get('body') != 'toc-dots'):
                s.append(P(f'{unit_label(x)} {"." * 12} {5 + 3 * k}', 'toc'))
        elif body == 'notes':
            for k in range(1, 9):
                s.append(P(f'{k}. {sentence(r)} See the ledger, p. {10 + k * 3}.', 'small'))
        elif body == 'biblio':
            for k in range(8):
                s.append(P(f'Fixture, R. Q. <i>The {r.choice(ADJS).title()} {r.choice(NOUNS).title()}</i>. '
                           f'Harbour Press, {1990 + k}.', 'small'))
        elif body == 'index':
            for w in sorted(set(NOUNS)):
                s.append(P(f'{w}, {r.randint(2, 9)}, {r.randint(10, 19)}–{r.randint(20, 29)}', 'index'))
        elif body == 'short':
            s.append(P(para(r, 3), 'body'))
        elif body == 'alsoby':
            for t in ['The Salt Road', 'Lanterns in the Archive', 'A Patient Bridge']:
                s.append(P(f'<i>{t}</i>', 'toc'))
        else:
            for _ in range(u.get('paras', 4)):
                s.append(P(para(r), 'body'))
            for sec in u['sections']:
                s.append(P(sec, 'section', (sec, lvl + 1) if spec['outline'] else None))
                for _ in range(3):
                    s.append(P(para(r), 'body'))
        s.append(PageBreak())
    path = os.path.join(out_dir, f'{name}.pdf')

    def footer(canvas, doc):
        if spec.get('page_numbers') and doc.page > 1:
            canvas.setFont('Times-Roman', 9)
            canvas.drawCentredString(A5[0] / 2, 10 * mm, str(doc.page))

    doc = Doc(path, pagesize=A5, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm,
              bottomMargin=18 * mm, title=title, author='R. Q. Fixture')
    doc.use_outline = spec['outline']
    doc.build(s, onFirstPage=footer, onLaterPages=footer)
    return path


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'pdf')
    os.makedirs(out, exist_ok=True)
    for name in FIXTURES:
        print(build(name, out))


if __name__ == '__main__':
    main()
