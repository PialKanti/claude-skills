#!/usr/bin/env python3
"""The five books of the 2.0.0 review, which all passed validation with wrong chapters.

  python3 review_fixtures.py [out_dir]       (needs reportlab)

  A_nonfiction       outline (nested), label + title, one title on the next page, printed contents
  B_novel_nooutline  no outline, "Chapter One" labels without titles
  C_parts_roman      outline, "PART ONE" alone on a page, then chapters headed only "I", "II"…
  D_numbers_titles   no outline, "1" + title
  E_titleonly        flat outline, title-only chapters, printed contents

Letter pages with the book's title as running head and a page number at the foot, both from
page 4 on. The text is random words from a fixed seed, so every build is the same.
"""
import os
import random
import sys

from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph, Spacer

HERE = os.path.dirname(os.path.abspath(__file__))
WORDS = (
    'the of and to in a is that for it as with was on be by this are or from at which but not have an they you were '
    'his her their one all would there what so up out if about who get go me when make can like time no just him know '
    'take people into year your good some could them see other than then now look only come its over think also back '
    'after use two how our work first well way even new want because any these give day most us decision chance belief '
    'group future outcome luck skill bet player hand table evidence truth bias memory habit').split()

BODY = ParagraphStyle('b', fontName='Times-Roman', fontSize=11, leading=14, firstLineIndent=18)
LABEL = ParagraphStyle('l', fontName='Helvetica-Bold', fontSize=14, alignment=TA_CENTER, spaceBefore=90, spaceAfter=6)
TITLE = ParagraphStyle('t', fontName='Helvetica', fontSize=22, alignment=TA_CENTER, spaceAfter=30, leading=26)
BIG = ParagraphStyle('g', fontName='Times-Bold', fontSize=40, alignment=TA_CENTER, spaceBefore=120, spaceAfter=30,
                     leading=44)
SECTION = ParagraphStyle('s', fontName='Times-Bold', fontSize=12, spaceBefore=14, spaceAfter=4)
SMALL = ParagraphStyle('m', fontName='Times-Roman', fontSize=9, leading=11)
CENTER = ParagraphStyle('c', parent=BODY, alignment=TA_CENTER, firstLineIndent=0)
TOC = ParagraphStyle('x', parent=BODY, firstLineIndent=0)
TOC2 = ParagraphStyle('y', parent=TOC, fontSize=10)


class Doc(BaseDocTemplate):
    def __init__(self, fn, book_title, outline, **k):
        super().__init__(fn, pagesize=letter, **k)
        self.book_title, self.use_outline, self.marks = book_title, outline, 0
        self.addPageTemplates([PageTemplate('p', [Frame(72, 72, 468, 630)], onPage=self.deco)])

    def deco(self, c, d):
        if d.page > 3:
            c.setFont('Times-Italic', 9)
            c.drawCentredString(306, 740, self.book_title.upper())
            c.setFont('Times-Roman', 9)
            c.drawCentredString(306, 50, str(d.page))

    def afterFlowable(self, fl):
        entry = getattr(fl, 'outline', None)
        if entry and self.use_outline:
            self.marks += 1
            self.canv.bookmarkPage(f'k{self.marks}')
            self.canv.addOutlineEntry(entry[0], f'k{self.marks}', level=entry[1])


def H(text, style, level, label=None):
    p = Paragraph(text, style)
    p.outline = (label or text, level)
    return p


def _specs(r):
    def secs(k):
        return [f"{r.choice(['Why', 'How', 'When', 'The', 'Our'])} {r.choice(WORDS)} {r.choice(WORDS)} matters {k}{j}"
                for j in range(3)]
    a = [dict(label='INTRODUCTION', title='Why This Is Not a Card Book',
              toc='INTRODUCTION: Why This Is Not a Card Book', n=3)]
    for i, t in enumerate(['Life Is Cards, Not Chess', 'Wanna Wager?', 'Learning From the Unfolding Future',
                           'The Buddy System'], 1):
        s = secs(i)
        if i == 2:
            s[1] = 'Tilt'
        if i == 3:
            s[2] = ('“One Hundred Burgers . . . and a large chocolate shake”: how accountability improves '
                    'decision-making in groups of friends')
        a.append(dict(label=f'CHAPTER {i}', title=t, toc=f'CHAPTER {i}: {t}', sections=s, n=5, title_next_page=i == 4))
    yield 'A_nonfiction', dict(title='Betting Minds', chapters=a, outline=True, printed_toc=True,
                               back=['ACKNOWLEDGMENTS', 'NOTES', 'BIBLIOGRAPHY', 'INDEX'])
    yield 'B_novel_nooutline', dict(
        title='The Quiet River', outline=False, back=['About the Author'],
        chapters=[dict(label=f'Chapter {w}', toc=f'Chapter {w}', n=6)
                  for w in ['One', 'Two', 'Three', 'Four', 'Five', 'Six']])
    c = [dict(part='PART ONE' if k < 3 else 'PART TWO', label=x, lstyle=BIG, toc=x, n=4)
         for k, x in enumerate(['I', 'II', 'III', 'IV', 'V', 'VI'])]
    c.append(dict(label='EPILOGUE', toc='EPILOGUE', n=2))
    yield 'C_parts_roman', dict(title='Seasons of Iron', chapters=c, back=['APPENDIX', 'INDEX'], outline=True,
                                parts=True)
    yield 'D_numbers_titles', dict(
        title='Small Hours', outline=False, back=['ACKNOWLEDGMENTS', 'NOTES'],
        chapters=[dict(label=str(i), lstyle=BIG, title=t, toc=f'{i} {t}', n=4)
                  for i, t in enumerate(['The Long Road', 'A Door Opens', 'Silver and Salt', 'Night Shift',
                                         'Homecoming'], 1)])
    yield 'E_titleonly', dict(
        title='Field Notes', outline=True, printed_toc=True, back=['NOTES', 'INDEX'],
        chapters=[dict(title=t, toc=t, n=5, sections=secs(k))
                  for k, t in enumerate(['Beginnings', 'The Middle Way', 'Hard Lessons', 'What Remains'])])


def expected(spec):
    chs = spec['chapters']
    parts = list(dict.fromkeys(c['part'] for c in chs if c.get('part')))
    front = ['CONTENTS'] if spec.get('printed_toc') else []
    return {
        'outline': spec['outline'],
        'parts': parts,
        'chapter_labels': front + [c['toc'] for c in chs] + spec['back'],
        'section_labels': [s for c in chs for s in c.get('sections', [])],
        'start': parts[0] if parts else chs[0]['toc'],
        'back': spec['back'],
        'head': spec['title'].upper(),
    }


def _build(path, spec, r):
    def sentence():
        n = r.randint(8, 22)
        w = [r.choice(WORDS) for _ in range(n)]
        if r.random() < .2:
            w.insert(r.randint(1, n - 1), r.choice(['Erik', 'Montana', 'Kasparov', 'Seattle']))
        return w[0].capitalize() + ' ' + ' '.join(w[1:]) + '.'

    def para():
        return ' '.join(sentence() for _ in range(r.randint(4, 9)))
    s = [Spacer(1, 200), Paragraph(spec['title'], TITLE), Paragraph('by Test Author', CENTER), PageBreak(),
         Paragraph('Copyright 2020 Test Author. All rights reserved.', SMALL), PageBreak()]
    if spec.get('printed_toc'):
        s.append(H('CONTENTS', LABEL, 0))
        for ch in spec['chapters']:
            s.append(Paragraph(ch['toc'], TOC))
            s += [Paragraph('&nbsp;&nbsp;&nbsp;&nbsp;' + sc, TOC2) for sc in ch.get('sections', [])]
        s += [Paragraph(b, TOC) for b in spec['back']] + [PageBreak()]
    part, level = None, 1 if spec.get('parts') else 0
    for ch in spec['chapters']:
        if ch.get('part') and ch['part'] != part:
            part = ch['part']
            s += [H(part, BIG, 0), PageBreak()]
        if ch.get('label'):
            s.append(H(ch['label'], ch.get('lstyle', LABEL), level, ch['toc']))
        if ch.get('title_next_page'):
            s.append(PageBreak())
        if ch.get('title'):
            s.append(Paragraph(ch['title'], TITLE) if ch.get('label') else H(ch['title'], TITLE, level, ch['toc']))
        for i in range(ch['n']):
            if i < len(ch.get('sections', [])):
                s.append(H(ch['sections'][i], SECTION, level + 1))
            s += [Paragraph(para(), BODY) for _ in range(r.randint(3, 6))]
        s.append(PageBreak())
    for b in spec['back']:
        s.append(H(b, LABEL, 0))
        for _ in range(12 if b == 'INDEX' else 6):
            if b == 'INDEX':
                s.append(Paragraph('; '.join(f'{r.choice(WORDS)}, {r.randint(3, 200)}, {r.randint(3, 200)}'
                                             for _ in range(8)), SMALL))
            else:
                s.append(Paragraph(para(), SMALL if b in ('NOTES', 'BIBLIOGRAPHY') else BODY))
        s.append(PageBreak())
    Doc(path, spec['title'], spec['outline'], title=spec['title'], author='Test Author').build(s)


def build_all(out_dir):
    """Build every book. Returns {name: (pdf path, expected structure)}."""
    os.makedirs(out_dir, exist_ok=True)
    r = random.Random(7)
    out = {}
    for name, spec in _specs(r):
        path = os.path.join(out_dir, f'{name}.pdf')
        _build(path, spec, r)
        out[name] = (path, expected(spec))
    return out


NAMES = ('A_nonfiction', 'B_novel_nooutline', 'C_parts_roman', 'D_numbers_titles', 'E_titleonly')

if __name__ == '__main__':
    for p, _ in build_all(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'pdf')).values():
        print(p)
