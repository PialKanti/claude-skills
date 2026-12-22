"""Cross-file processing: blocks are one sequence across calibre's file splits."""
import os
import re

from bs4 import BeautifulSoup

import cleanup_epub
from booklib import Book, norm
from epubkit import body_text, make_epub


def spine_html(folder):
    b = Book(folder)
    return [(d.href, d.soup) for d in b.docs]


def all_text(folder):
    return ' '.join(' '.join(s.body.get_text(' ').split()) for _, s in spine_html(folder))


def ncx_targets(folder):
    ncx = open(os.path.join(folder, 'toc.ncx'), encoding='utf-8').read()
    return re.findall(r'<text>([^<]*)</text></navLabel>\s*<content src="([^"]+)"', ncx)


def resolve(folder, src):
    path, _, frag = src.partition('#')
    soup = BeautifulSoup(open(os.path.join(folder, path), encoding='utf-8').read(), 'lxml')
    return soup.find(id=frag)


def test_paragraph_split_across_files_is_joined(tmp_path):
    f = make_epub(str(tmp_path), [
        ('a.html', '<p class="calibre1"><b>CHAPTER 1</b></p><p class="calibre1"><b>The Start</b></p>'
                   f'<p class="calibre1">{body_text(40)} It was a long and winding</p>'),
        ('b.html', '<p class="calibre1"><a id="p2"></a>road that led all the way home to the harbour.</p>'),
    ])
    stats = cleanup_epub.run(f)
    assert stats.get('merged') == 1
    assert 'long and winding road that led' in all_text(f)


def test_label_and_title_in_different_files_become_one_h2(tmp_path):
    f = make_epub(str(tmp_path), [
        ('a.html', f'<p class="calibre1"><a id="p1"></a><b>CHAPTER 1</b></p><p>{body_text(80)}</p>'
                   '<p class="calibre1"><a id="p3"></a><b>CHAPTER 2</b></p>'),
        ('b.html', '<p class="calibre1"><a id="p4"></a><b>The Second Title</b></p>'
                   f'<p>{body_text(80)}</p>'),
    ], toc=[('CHAPTER 1: First', 'a.html#p1', []), ('CHAPTER 2: The Second Title', 'a.html#p3', [])])
    stats = cleanup_epub.run(f)
    assert stats['chapters'] == 2 and not stats.get('unmatched_toc')
    targets = dict(ncx_targets(f))
    h = resolve(f, targets['CHAPTER 2: The Second Title'])
    assert h.name == 'h2'
    assert norm(h.get_text()) == norm('CHAPTER 2 The Second Title')
    # the outline's title is used when the book doesn't print one next to the label
    h1 = resolve(f, targets['CHAPTER 1: First'])
    assert norm(h1.get_text()) == norm('CHAPTER 1 First')
    # the opener and its text are in one file, which starts with the heading
    docs = spine_html(f)
    soup = next(s for href, s in docs if s.find(id=h['id']) is not None)
    first = next(c for c in soup.body.children if getattr(c, 'name', None))
    assert first.get('id') == h['id']


def test_empty_files_are_removed_from_manifest_and_spine(tmp_path):
    f = make_epub(str(tmp_path), [
        ('a.html', f'<p><b>CHAPTER 1</b></p><p><b>One</b></p><p>{body_text(50)}</p>'),
        ('b.html', '<p class="calibre1"> </p><p></p>'),
        ('c.html', f'<p><b>CHAPTER 2</b></p><p><b>Two</b></p><p>{body_text(50)}</p>'),
    ])
    cleanup_epub.run(f)
    b = Book(f)
    assert len(b.docs) == 2
    opf = open(os.path.join(f, 'content.opf'), encoding='utf-8').read()
    for old in ('a.html', 'b.html', 'c.html'):
        assert old not in opf
        assert not os.path.exists(os.path.join(f, old))
    for d in b.docs:
        assert os.path.exists(d.path)


def test_rechunk_rewrites_internal_links(tmp_path):
    f = make_epub(str(tmp_path), [
        ('a.html', '<p><b>CONTENTS</b></p><p><a href="c.html#target">CHAPTER 2: Two</a></p>'
                   f'<p><b>CHAPTER 1</b></p><p><b>One</b></p><p>{body_text(50)}</p>'),
        ('c.html', f'<p><a id="target"></a><b>CHAPTER 2</b></p><p><b>Two</b></p><p>{body_text(50)}</p>'),
    ])
    cleanup_epub.run(f)
    for href, soup in spine_html(f):
        for a in soup.find_all('a', href=True):
            path, _, frag = a['href'].partition('#')
            assert path and os.path.exists(os.path.join(f, path)), a['href']
            if frag:
                assert resolve(f, a['href']) is not None, a['href']


def test_glued_section_heading_is_split_off_the_title(tmp_path):
    f = make_epub(str(tmp_path), [
        ('a.html', f'<p><a id="p1"></a><b>CHAPTER 1</b></p><p><b>Salt</b></p><p>{body_text(60)}</p>'
                   f'<p>Tea-stall arguments {body_text(60, "Everyone")}</p>'),
    ], toc=[('CHAPTER 1: Salt', 'a.html#p1', [('Tea-stall arguments', 'a.html#p1', [])])])
    stats = cleanup_epub.run(f, toc_depth='sections')
    assert stats['sections'] == 1 and not stats.get('unmatched_toc')
    targets = dict(ncx_targets(f))
    h3 = resolve(f, targets['Tea-stall arguments'])
    assert h3.name == 'h3' and h3.get_text().strip() == 'Tea-stall arguments'
    assert h3.find_next_sibling('p').get_text().startswith('Everyone')
