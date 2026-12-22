"""The four structure bugs of 2.0.0, each at its cause. No calibre or poppler needed."""
import pytest

import cleanup_epub
import pdflayout
import structure
from booklib import Book, norm
from epubkit import body_text, layout_xml, make_epub, text_lines
from test_crossfile import ncx_targets, resolve


@pytest.fixture
def convert(tmp_path, monkeypatch):
    """Run the cleanup on a staging EPUB with the given PDF layout."""
    def go(files, pages, toc=(), outline='', **k):
        monkeypatch.setattr(pdflayout, '_pdftohtml', lambda pdf: layout_xml(pages, outline))
        f = make_epub(str(tmp_path / 'b'), files, toc=toc)
        return cleanup_epub.run(f, pdf='book.pdf', **k), f
    return go


def label(text, size=14):
    return (text, 110, size, True)


def p(page, text):
    a = f'<a id="p{page}"></a>' if page else ''
    return f'<p class="calibre1">{a}{text}</p>'


CHAPTERS = [('a.html', p(1, 'Title') + p(2, '<b>Chapter One</b>') + p(0, body_text(80)) +
             p(3, '<b>Chapter Two</b>') + p(0, body_text(80)) + p(4, '<b>Chapter Three</b>') + p(0, body_text(80)))]
PAGES = [[('Title', 300, 20, False)]] + [[label(f'Chapter {n}')] + text_lines(top=150)
                                         for n in ('One', 'Two', 'Three')]


# 1 ---------------------------------------------------------------- the outline is the PDF's
def test_staging_ncx_is_not_an_outline(convert):
    guess = [('Chapter Two', 'a.html#p3', []), ('Chapter Three', 'a.html#p4', [])]
    stats, f = convert(CHAPTERS, PAGES, toc=guess)
    assert stats['toc_source'] == 'detected'
    assert [x for x, _ in ncx_targets(f)] == ['Chapter One', 'Chapter Two', 'Chapter Three']
    assert stats['start_reading'] == 'Chapter One'


def test_chapter_the_outline_lacks_is_added(convert):
    stats, f = convert(CHAPTERS, PAGES, outline='<item page="2">Chapter One</item><item page="4">Chapter Three</item>')
    assert stats['toc_source'] == 'outline' and stats['chapters_added'] == ['Chapter Two']
    assert [x for x, _ in ncx_targets(f)] == ['Chapter One', 'Chapter Two', 'Chapter Three']
    assert stats['expected_top'] == 3


# 2 ---------------------------------------------------------------- page anchors
def seq_of(tmp_path, files):
    book = Book(make_epub(str(tmp_path), files))
    return book, structure.Seq(book)


def test_anchor_of_a_removed_block_moves_to_the_next_file(tmp_path):
    book, seq = seq_of(tmp_path, [('a.html', p(1, 'Text.') + p(2, 'HEAD')), ('b.html', p(0, '7') + p(0, 'More.'))])
    structure._remove_keep_ids(seq, 1)
    seq.refresh()
    assert [seq.text(k) for k in range(len(seq.els))] == ['Text.', '7', 'More.']
    assert seq.els[1].find('a', id='p2') is not None
    assert seq.pages == [(1, 1), (2, 2), (2, 2)]


def test_several_anchors_keep_their_order_and_the_blocks_own_id(tmp_path):
    book, seq = seq_of(tmp_path, [('a.html', '<p id="x"><a id="p2"></a><a id="p3"></a>HEAD</p>' + p(0, 'More.'))])
    structure._remove_keep_ids(seq, 0)
    assert [a['id'] for a in book.docs[0].soup.find('p').find_all('a')] == ['x', 'p2', 'p3']


def test_anchor_at_the_end_of_the_book_or_before_an_image_stays_loose(tmp_path):
    book, seq = seq_of(tmp_path, [('a.html', p(1, 'Text.') + p(2, 'HEAD') + '<img src="i.png"/>' + p(3, 'FOOT'))])
    structure._remove_keep_ids(seq, 1)
    structure._remove_keep_ids(seq, 3)
    seq.refresh()
    assert [(e.name, e.get('id')) for e in seq.els] == [('p', None), ('a', 'p2'), ('img', None), ('a', 'p3')]
    assert [s for s, _ in seq.pages] == [1, 2, 2, 3]


def test_page_spans_reads_anchors_between_blocks(tmp_path):
    _, seq = seq_of(tmp_path, [('a.html', p(1, 'One.') + '<a id="p2"></a>' + p(0, 'Two.')), ('b.html', p(0, 'Two.'))])
    assert seq.pages == [(1, 1), (2, 2), (2, 2), (2, 2)]


def test_number_only_chapters_across_files(convert):
    """A running head alone at the end of each file, the chapter number in the next one."""
    files, pages = [('f0.html', p(1, 'Title'))], [[('Title', 300, 20, False)]]
    n = 1
    for ch in (1, 2, 3, 4):
        n += 1
        body = p(n, '<i>SMALL HOURS</i>') if ch > 1 else ''
        files.append((f'f{ch}.html', p(0 if ch > 1 else n, f'<b>{ch}</b>') + p(0, f'<b>Title {"ABCD"[ch - 1]}</b>') +
                      p(0, body_text(90))))
        if body:
            name, html = files[-2]
            files[-2] = (name, html + body)
        pages.append(([('SMALL HOURS', 30, 9, False)] if ch > 1 else []) +
                     [(str(ch), 110, 40, True), (f'Title {"ABCD"[ch - 1]}', 170, 22, False)] + text_lines(top=230))
    stats, f = convert(files, pages, title='Small Hours')
    assert [h['toc'] for h in stats['headings']] == [f'{k}: Title {c}' for k, c in zip('1234', 'ABCD')]


# 3 ---------------------------------------------------------------- running heads
def test_running_heads_leave_the_text_and_never_become_headings(convert):
    half = body_text(60)[:-1]
    files = [('a.html', p(1, '<b>The Long Road</b>') + p(0, body_text(60)) + p(0, half) +
              p(2, '<i>The Long Road</i>') + p(0, 'and so the bell went on. ' + body_text(40)) +
              p(3, f'<i>The Long Road</i> {body_text(50)}') +
              f'<p>{half} <a id="p4"></a><i>The Long Road</i> and then it rained.</p>' +
              p(5, '<b>Homecoming</b>') + p(0, body_text(60)) + p(6, '<i>Homecoming</i>') + p(0, body_text(60)))]
    head = [('The Long Road', 30, 9, False)]
    pages = [[label('The Long Road', 20)] + text_lines(top=160), *[head + text_lines() for _ in range(3)],
             [label('Homecoming', 20)] + text_lines(top=160), [('Homecoming', 30, 9, False)] + text_lines()]
    stats, f = convert(files, pages)
    assert [h['toc'] for h in stats['headings']] == ['The Long Road', 'Homecoming']
    text = ' '.join(d.body.get_text(' ') for d in Book(f).docs)
    assert text.count('The Long Road') == 1 and text.count('Homecoming') == 1
    assert stats['merged'] == 1                      # the paragraph the head had split
    assert 'window and then it rained' in ' '.join(text.split()) or 'and then it rained' in text


def test_number_and_title_of_a_head_as_two_blocks(convert):
    """Two pieces on one line of the PDF can come out of calibre as two paragraphs."""
    files = [('a.html', p(1, '<b>The Long Road</b>') + p(0, body_text(60)) + ''.join(
        p(n, str(n)) + p(0, 'The Long Road') + p(0, body_text(60)) for n in (2, 3, 4)))]
    pages = [[label('The Long Road', 20)] + text_lines(top=160)] + [
        [(str(n), 30, 9, False), ('The Long Road', 30, 9, False)] + text_lines() for n in (2, 3, 4)]
    stats, f = convert(files, pages)
    assert ' '.join(d.body.get_text(' ') for d in Book(f).docs).count('The Long Road') == 1


def test_a_head_that_could_not_be_placed_is_not_a_heading(convert):
    # in the middle of a page's text, where it can't be told from the text by position
    files = [('a.html', p(1, '<b>Chapter 1</b>') + p(0, body_text(60)) + p(2, body_text(60)) + p(0, 'Chapter 1') +
              p(0, body_text(60)) + p(3, '<b>Chapter 2</b>') + p(0, body_text(60)))]
    pages = [[label('Chapter 1')] + text_lines(top=160), [('Chapter 1', 30, 9, False)] + text_lines(),
             [label('Chapter 2')] + text_lines(top=160)]
    stats, f = convert(files, pages)
    assert [h['toc'] for h in stats['headings']] == ['Chapter 1', 'Chapter 2']
    assert 'Chapter 1' in resolve(f, ncx_targets(f)[0][1]).get_text()


# 4 ---------------------------------------------------------------- titles
PARTS = [('a.html', p(1, 'Title') + p(2, '<b>PART ONE</b>') + p(3, '<b>I</b>') + p(0, body_text(80)) +
          p(4, '<b>II</b>') + p(0, body_text(80)))]
PART_PAGES = [[('Title', 300, 20, False)], [label('PART ONE', 40)]] + [
    [label(n, 40)] + text_lines(top=170) for n in ('I', 'II')]


@pytest.mark.parametrize('outline', [
    '', '<item page="2">PART ONE</item><outline><item page="3">I</item><item page="4">II</item></outline>'])
def test_a_part_does_not_take_the_next_chapters_numeral(convert, outline):
    stats, _ = convert(PARTS, PART_PAGES, outline=outline)
    assert [(h['role'], h['toc']) for h in stats['headings']] == [('part', 'PART ONE'), ('chapter', 'I'),
                                                                 ('chapter', 'II')]


def test_a_part_does_not_take_a_title_only_chapter_on_the_next_page(convert):
    files = [('a.html', PARTS[0][1].replace('<b>I</b>', '<b>Salt</b>').replace('<b>II</b>', '<b>Iron</b>'))]
    pages = PART_PAGES[:2] + [[label(n, 40)] + text_lines(top=170) for n in ('Salt', 'Iron')]
    stats, _ = convert(files, pages)
    assert [h['toc'] for h in stats['headings']] == ['PART ONE', 'Salt', 'Iron']


def test_label_and_title_as_two_outline_entries_stay_one_opener(convert):
    files = [('a.html', p(1, '<b>STAVE ONE.</b>') + p(0, '<b>MARLEY’S GHOST.</b>') + p(0, body_text(80)) +
              p(2, '<b>STAVE TWO.</b>') + p(0, '<b>THE SPIRITS.</b>') + p(0, body_text(80)))]
    pages = [[label(a), (b, 140, 14, True)] + text_lines(top=190)
             for a, b in (('STAVE ONE.', 'MARLEY’S GHOST.'), ('STAVE TWO.', 'THE SPIRITS.'))]
    stats, f = convert(files, pages, outline=''.join(
        f'<item page="{n}">{a}</item><outline><item page="{n}">{b}</item></outline>'
        for n, a, b in ((1, 'STAVE ONE.', 'MARLEY’S GHOST.'), (2, 'STAVE TWO.', 'THE SPIRITS.'))))
    assert stats['titles_merged'] == 2
    assert [norm(x) for x, _ in ncx_targets(f)] == [norm('STAVE ONE MARLEY’S GHOST'), norm('STAVE TWO THE SPIRITS')]
