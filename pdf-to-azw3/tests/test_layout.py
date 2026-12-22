"""pdflayout: what is a running head, and what the PDF's own outline says. No PDF tools needed."""
from epubkit import layout_xml, text_lines
from pdflayout import Layout


def head(text, size=9, bold=False):
    return (text, 30, size, bold)


def opener(text, top=110, size=20):
    return (text, top, size, True)


def furniture(pages, **k):
    lay = Layout(xml=layout_xml(pages, k.pop('outline', '')), **k)
    return [sorted(lay.furniture.get(p, ())) for p in range(1, len(pages) + 1)], lay


def plain(n):
    return [text_lines() for _ in range(n)]


def test_head_on_three_consecutive_pages_of_a_long_book():
    f, _ = furniture([text_lines(), *[[head('A note on tides')] + text_lines() for _ in range(3)], *plain(40)])
    assert f[1:4] == [['A note on tides']] * 3


def test_head_on_every_second_page():
    pages = plain(40)
    for p in (10, 12, 14):
        pages[p] = [head('A note on tides')] + pages[p]
    f, _ = furniture(pages)
    assert [p for p, x in enumerate(f) if x] == [10, 12, 14]


def test_line_seen_twice_that_matches_nothing_is_kept():
    f, _ = furniture([[head('A note on tides')] + text_lines(), [head('A note on tides')] + text_lines(), *plain(20)])
    assert not any(f)


def test_head_printed_once_matches_a_heading_of_the_body():
    f, lay = furniture([[opener('Ash')] + text_lines(top=160), [head('Ash')] + text_lines(), *plain(20)])
    assert f[0] == [] and f[1] == ['Ash']
    assert [r.page for r in lay.runs if r.text == 'Ash'] == [1]


def test_head_matches_the_title_part_of_an_outline_label():
    f, _ = furniture([[('CHAPTER 1', 100, 11, False), ('Ash', 120, 11, False)] + text_lines(top=160),
                      [head('Ash')] + text_lines(), *plain(20)], outline='<item page="1">CHAPTER 1: Ash</item>')
    assert f[0] == [] and f[1] == ['Ash']


def test_head_matches_the_book_title():
    pages = [plain(1)[0], [head('SMALL HOURS')] + text_lines(), *plain(20)]
    assert furniture(pages, title='Small Hours: A Novel')[0][1] == ['SMALL HOURS']
    assert furniture(pages, title='Another Book')[0][1] == []


def test_opener_printed_in_the_margin_zone_is_not_furniture():
    # in larger type, over its own running heads
    f, _ = furniture([[head('The Long Road', 20, True)] + text_lines(), *[[head('The Long Road')] + text_lines()
                                                                         for _ in range(4)], *plain(4)])
    assert f[0] == [] and f[1:5] == [['The Long Road']] * 4
    # in small bold type, where its outline entry points
    f, _ = furniture([[head('CHAPTER 1', 12, True)] + text_lines(), *plain(3)],
                     outline='<item page="1">CHAPTER 1</item>')
    assert f[0] == []


def test_labels_at_the_top_of_short_chapters_are_not_one_running_head():
    f, _ = furniture([[head(f'Chapter {n}', 12, True)] + text_lines() for n in range(1, 6)])
    assert not any(f)


def test_first_line_of_the_text_is_not_a_running_head():
    # a contents line at the top of a page, close to the next line, equal to a heading
    f, _ = furniture([[('Ash', 60, 11, False), ('Homecoming', 75, 11, False)], [opener('Ash')] + text_lines(top=160),
                      *plain(5)])
    assert f[0] == []


def test_large_page_numbers_go_and_a_chapter_number_stays():
    f, _ = furniture([[(str(n), 770, 16, False)] + text_lines() for n in range(1, 7)])
    assert f == [[str(n)] for n in range(1, 7)]
    f, _ = furniture([*plain(3), [head('7', 30, True)] + text_lines(), *plain(3)])
    assert not any(f)


def test_outline_is_read_with_pages_and_levels():
    xml = layout_xml(plain(3), '<item page="1">PART ONE</item><outline><item page="2">I</item></outline>'
                               '<item>No page</item>')
    assert Layout(xml=xml).outline == [('PART ONE', 1, [('I', 2, [])]), ('No page', None, [])]
    assert Layout(xml=layout_xml(plain(2))).outline == []
