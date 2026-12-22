"""Contents (NCX) entries are moved from PDF page anchors onto their headings."""
import os
import re

from bs4 import BeautifulSoup

import cleanup_epub
from booklib import norm
from epubkit import body_text, make_epub


def targets(folder):
    ncx = open(os.path.join(folder, 'toc.ncx'), encoding='utf-8').read()
    return re.findall(r'<text>([^<]*)</text></navLabel>\s*<content src="([^"]+)"', ncx)


def land(folder, src):
    path, _, frag = src.partition('#')
    soup = BeautifulSoup(open(os.path.join(folder, path), encoding='utf-8').read(), 'lxml')
    return soup.find(id=frag)


def test_entry_pointing_at_page_top_moves_forward_to_heading(tmp_path):
    # the page starts with the end of the previous chapter's text, the heading comes later
    f = make_epub(str(tmp_path), [('a.html',
        f'<p><a id="p1"></a><b>CHAPTER 1</b></p><p><b>One</b></p><p>{body_text(80)}</p>'
        f'<p><a id="p2"></a>{body_text(40, "More")}</p><p>{body_text(30, "Last")}</p>'
        f'<p><b>CHAPTER 2</b></p><p><b>Two</b></p><p>{body_text(80)}</p>')],
        toc=[('CHAPTER 1: One', 'a.html#p1', []), ('CHAPTER 2: Two', 'a.html#p2', [])])
    stats = cleanup_epub.run(f)
    assert not stats.get('unmatched_toc')
    for label, src in targets(f):
        h = land(f, src)
        assert h is not None and h.name == 'h2' and norm(h.get_text()) == norm(label)
        assert '#p' not in src


def test_entry_pointing_after_heading_moves_backward(tmp_path):
    # the heading sits at the bottom of page 2; the outline points at page 3
    f = make_epub(str(tmp_path), [('a.html',
        f'<p><a id="p1"></a><b>CHAPTER 1</b></p><p><b>One</b></p><p>{body_text(80)}</p>'
        f'<p><b>CHAPTER 2</b></p><p><b>Two</b></p>'
        f'<p><a id="p3"></a>{body_text(80)}</p><p>{body_text(80)}</p>')],
        toc=[('CHAPTER 1: One', 'a.html#p1', []), ('CHAPTER 2: Two', 'a.html#p3', [])])
    stats = cleanup_epub.run(f)
    assert not stats.get('unmatched_toc')
    h = land(f, dict(targets(f))['CHAPTER 2: Two'])
    assert h.name == 'h2' and norm(h.get_text()) == norm('CHAPTER 2: Two')


def test_smart_punctuation_still_matches(tmp_path):
    f = make_epub(str(tmp_path), [('a.html',
        f'<p><a id="p1"></a><b>CHAPTER 1</b></p><p><b>One</b></p><p>{body_text(80)}</p>'
        f'<p><b>Waiting … and “Waiting”</b></p><p>{body_text(80)}</p>')],
        toc=[('CHAPTER 1: One', 'a.html#p1', [('Waiting . . . and "Waiting"', 'a.html#p1', [])])])
    stats = cleanup_epub.run(f, toc_depth='sections')
    assert not stats.get('unmatched_toc')
    h = land(f, dict(targets(f))['Waiting . . . and &quot;Waiting&quot;'])
    assert h.name == 'h3'


def test_unmatched_entry_is_reported_and_dropped(tmp_path):
    f = make_epub(str(tmp_path), [('a.html',
        f'<p><a id="p1"></a><b>CHAPTER 1</b></p><p><b>One</b></p><p>{body_text(80)}</p>'
        f'<p><a id="p2"></a><b>CHAPTER 2</b></p><p><b>Two</b></p><p>{body_text(80)}</p>')],
        toc=[('CHAPTER 1: One', 'a.html#p1', []), ('A Chapter That Is Not There', 'a.html#p2', []),
             ('CHAPTER 2: Two', 'a.html#p2', [])])
    stats = cleanup_epub.run(f)
    assert stats['unmatched_toc'] == ['A Chapter That Is Not There']
    labels = [l for l, _ in targets(f)]
    assert labels == ['CHAPTER 1: One', 'CHAPTER 2: Two']


def test_toc_depth_chapters_keeps_sections_out_of_ncx(tmp_path):
    files = [('a.html',
              f'<p><a id="p1"></a><b>CHAPTER 1</b></p><p><b>One</b></p><p>{body_text(80)}</p>'
              f'<p><b>First part</b></p><p>{body_text(80)}</p>')]
    toc = [('CHAPTER 1: One', 'a.html#p1', [('First part', 'a.html#p1', [])])]
    f = make_epub(str(tmp_path / 'c'), files, toc)
    cleanup_epub.run(f, toc_depth='chapters')
    assert [l for l, _ in targets(f) if l != 'Contents'] == ['CHAPTER 1: One']
    g = make_epub(str(tmp_path / 's'), files, toc)
    cleanup_epub.run(g, toc_depth='sections')
    assert [l for l, _ in targets(g)] == ['CHAPTER 1: One', 'First part']
