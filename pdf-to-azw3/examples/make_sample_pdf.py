#!/usr/bin/env python3
"""Build examples/sample-book.pdf: a short original book for testing the skill.

It has the things PDFs usually get wrong: a contents page, chapter openers,
section headings, a figure, page numbers, and paragraphs that cross pages.
The text is original and free to share.

  pip install reportlab matplotlib
  python3 make_sample_pdf.py
"""
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer)

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'sample-book.pdf')

body = ParagraphStyle('body', fontName='Times-Roman', fontSize=11, leading=15, spaceAfter=7, firstLineIndent=0)
label = ParagraphStyle('label', fontName='Helvetica-Bold', fontSize=11, alignment=1, spaceBefore=40)
ctitle = ParagraphStyle('ctitle', fontName='Times-Bold', fontSize=20, alignment=1, spaceAfter=24, leading=24)
section = ParagraphStyle('section', fontName='Times-Bold', fontSize=13, spaceBefore=10, spaceAfter=6)
toc = ParagraphStyle('toc', fontName='Times-Roman', fontSize=11, leading=17)
center = ParagraphStyle('center', fontName='Times-Italic', fontSize=12, alignment=1, spaceBefore=120)
title = ParagraphStyle('title', fontName='Times-Bold', fontSize=28, alignment=1, spaceBefore=140, leading=34)
author = ParagraphStyle('author', fontName='Times-Roman', fontSize=16, alignment=1, spaceBefore=20)

LOREM = [
    "The river town woke slowly. Fishing boats came in with the tide, and the market filled with the smell of "
    "salt, wet rope and frying onions. Nobody in the town owned a clock that agreed with any other clock, so "
    "people met when the light was right and the work was done, which turned out to be precise enough.",
    "Every plan in the town began the same way. Someone noticed a problem, talked about it at the tea stall, and "
    "waited to see who disagreed. The ones who disagreed were not a nuisance; they were the reason the plan "
    "survived the first heavy rain. A bridge that nobody argued about was a bridge nobody had checked.",
    "Rafi kept a notebook of decisions. On the left page he wrote what he knew when he chose; on the right page, "
    "written weeks later, what actually happened. The gap between the two pages taught him more than either "
    "page did alone, because it showed which surprises were bad luck and which were bad thinking.",
    "When the monsoon came early, the notebook earned its keep. The rice could be cut now, a little green, or "
    "left another week in the hope that the clouds would pass. Rafi looked back through the right-hand pages "
    "and found that early storms had broken their promises four years out of five.",
    "The town did not become wise all at once. It became slightly less surprised each season, and that small, "
    "steady change was worth more than any single good guess. Good judgement, it turned out, was mostly a "
    "habit of writing things down before the answer arrived.",
]


def figure():
    path = os.path.join(HERE, '_figure.png')
    fig, ax = plt.subplots(figsize=(4.2, 2.4), dpi=150)
    years = list(range(2016, 2026))
    ax.plot(years, [5, 7, 6, 9, 8, 11, 12, 11, 14, 15], marker='o', color='black', linewidth=1.5)
    ax.set_title('Early-harvest years that paid off', fontsize=10)
    ax.set_ylabel('Harvests', fontsize=8)
    ax.tick_params(labelsize=7)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def page_number(canvas, doc):
    if doc.page > 3:
        canvas.setFont('Times-Roman', 9)
        canvas.drawCentredString(A5[0] / 2, 10 * mm, str(doc.page))


def main():
    s = []
    s += [Paragraph('The Notebook of Decisions', title), Paragraph('A. N. Example', author), PageBreak()]
    s += [Paragraph('To everyone who writes it down first', center), PageBreak()]
    s += [Paragraph('CONTENTS', label), Spacer(1, 16)]
    for t in ['CHAPTER 1 The River Town', 'Tea-stall arguments', 'The left page and the right page',
              'CHAPTER 2 The Early Monsoon', 'Reading the record', 'A slightly smaller surprise']:
        s.append(Paragraph(t, toc))
    s.append(PageBreak())

    s += [Paragraph('CHAPTER 1', label), Paragraph('The River Town', ctitle)]
    s += [Paragraph(LOREM[0], body), Paragraph('Tea-stall arguments', section)]
    s += [Paragraph(LOREM[1], body)] * 3
    s += [Paragraph('The left page and the right page', section), Paragraph(LOREM[2], body)]
    s += [Paragraph(LOREM[0] + ' ' + LOREM[1], body)] * 2
    s += [Image(figure(), width=100 * mm, height=57 * mm), Paragraph(LOREM[4], body), PageBreak()]

    s += [Paragraph('CHAPTER 2', label), Paragraph('The Early Monsoon', ctitle)]
    s += [Paragraph(LOREM[3], body), Paragraph('Reading the record', section)]
    s += [Paragraph(LOREM[2] + ' ' + LOREM[3], body)] * 3
    s += [Paragraph('A slightly smaller surprise', section)]
    s += [Paragraph(LOREM[4] + ' ' + LOREM[1], body)] * 3

    doc = SimpleDocTemplate(OUT, pagesize=A5, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title='The Notebook of Decisions', author='A. N. Example')
    doc.build(s, onFirstPage=page_number, onLaterPages=page_number)
    os.remove(os.path.join(HERE, '_figure.png'))
    print('wrote', OUT)


if __name__ == '__main__':
    main()
