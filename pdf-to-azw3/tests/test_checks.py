"""check_structure: the checks that would have caught the 2.0.0 bugs, firing and staying quiet."""
import check_structure as cs
from booklib import Book
from epubkit import body_text, layout_xml, make_epub, text_lines
from pdflayout import Layout


def book(tmp_path, body, start=None):
    f = make_epub(str(tmp_path), [(f'f{i}.html', b) for i, b in enumerate(body)])
    b = Book(f)
    if start is not None:
        b.set_guide('text', f'f{start}.html', 'Start')
        b.save_opf()
    return f


def front(folder):
    return next((s, d) for n, s, d in cs.check(folder)[0] if n.startswith('Front matter'))


def test_front_matter_share(tmp_path):
    ch = f'<h2>Chapter One</h2><p>{body_text(400)}</p>'
    assert front(book(tmp_path / 'a', [f'<p>{body_text(10)}</p>', ch, ch], 1))[0] == 'ok'
    status, detail = front(book(tmp_path / 'b', [ch, ch, ch], 1))       # Chapter One before the start
    assert status == 'warn' and '33' in detail


HEAD = ('Ash and Salt', 30, 9, False)
PAGES = [[('Ash and Salt', 110, 20, True)] + text_lines(top=160)] + [[HEAD] + text_lines() for _ in range(3)]


def heads(tmp_path, body, pages=PAGES):
    return cs.check_running_heads(Book(book(tmp_path, [body])), Layout(xml=layout_xml(pages)))


def test_running_heads_gone_is_info(tmp_path):
    _, status, detail = heads(tmp_path, f'<h2>Ash and Salt</h2><p>{body_text(50)}</p>')
    assert status == 'info' and 'gone' in detail


def test_running_heads_left_in_the_text_warn(tmp_path):
    h = f'<h2>Ash and Salt</h2><p>{body_text(50)}</p>'
    assert heads(tmp_path / 'a', h + '<p>Ash and Salt</p>')[1] == 'warn'
    assert heads(tmp_path / 'b', h + '<p>the bell Ash and Salt rang on.</p>')[1] == 'warn'


def test_a_running_head_as_heading_warns(tmp_path):
    h = f'<h2>Ash and Salt</h2><p>{body_text(50)}</p>'
    assert 'heading 2 times' in heads(tmp_path / 'a', h + h)[2]
    assert 'only printed in page margins' in heads(tmp_path / 'b', h, [text_lines()] + PAGES[1:])[2]


def test_contents_lines_and_books_without_heads_stay_quiet(tmp_path):
    h = f'<p class="tocentry"><a href="#x">Ash and Salt</a></p><h2>Ash and Salt</h2><p>{body_text(50)}</p>'
    assert heads(tmp_path / 'a', h)[1] == 'info'
    assert heads(tmp_path / 'b', h, [PAGES[0], text_lines()])[1] == 'ok'


PDF_TEXT = ('CONTENTS\n\nChapter 1\n\nChapter 2\n\nChapter 9\n\f'
            'Chapter 1\n\nText that ends in\nChapter 7.\n\f'
            'CHAPTER TWO: Salt\n\nThe rest of\n\nchapter 8\n\fChapter 2\n\nMore text.\n')


def test_labels_are_read_from_pdftotext():
    assert cs.pdf_labels(PDF_TEXT) == {'chapter#1': 'Chapter 1', 'chapter#2': 'CHAPTER TWO'}
    assert cs.pdf_labels(PDF_TEXT + '\fSection 1. General Terms\n') == cs.pdf_labels(PDF_TEXT)
    assert cs.pdf_labels('Section 1\n\nText.\n') == {'section#1': 'Section 1'}


def test_missing_chapter_label_warns(tmp_path):
    one, two = (f'<h2><span>{x}</span></h2><p>{body_text(40)}</p>' for x in ('Chapter One', 'Chapter Two'))
    assert cs.check_labels(Book(book(tmp_path / 'a', [one, two])), PDF_TEXT)[1] == 'ok'
    _, status, detail = cs.check_labels(Book(book(tmp_path / 'b', [one])), PDF_TEXT)
    assert status == 'warn' and 'CHAPTER TWO' in detail
    # chapters headed by the bare number
    assert cs.check_labels(Book(book(tmp_path / 'c', ['<h2>1</h2><p>x</p><h2>2</h2><p>x</p>'])), PDF_TEXT)[1] == 'ok'
    assert cs.check_labels(Book(book(tmp_path / 'd', [one])), 'No labels here.')[1] == 'info'
