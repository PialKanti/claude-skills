"""Convert every fixture PDF with pdf2azw3.py and assert the structure checks pass.

Needs calibre and poppler (run it in the Docker image: tools/run-in-docker.sh).
Output stays in tests/out/e2e/<fixture>/ for inspection (gitignored).
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

from booklib import norm

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', 'scripts')
OUT = os.path.join(HERE, 'out', 'e2e')
sys.path.insert(0, os.path.join(HERE, 'fixtures'))
import make_fixtures  # noqa: E402

pytestmark = [pytest.mark.e2e,
              pytest.mark.skipif(not shutil.which('ebook-convert') or not shutil.which('pdftohtml'),
                                 reason='needs calibre and poppler')]

CASES = [(name, 'chapters') for name in make_fixtures.FIXTURES] + [('outline-nested', 'sections'),
                                                                    ('no-outline-titles', 'sections')]


@pytest.fixture(scope='session')
def pdfs():
    d = os.path.join(OUT, 'pdf')
    os.makedirs(d, exist_ok=True)
    return {name: make_fixtures.build(name, d) for name in make_fixtures.FIXTURES}


def convert(pdf, out, depth):
    shutil.rmtree(out, ignore_errors=True)
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'pdf2azw3.py'), pdf, '--out-dir', out,
                        '--toc-depth', depth], capture_output=True, text=True, timeout=1200)
    with open(out + '.log', 'w') as f:
        f.write(r.stdout + r.stderr)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return json.load(open(os.path.join(out, 'report.json')))


@pytest.mark.parametrize('name,depth', CASES, ids=[f'{n}-{d}' for n, d in CASES])
def test_fixture(pdfs, name, depth):
    exp = make_fixtures.expected(name)
    rep = convert(pdfs[name], os.path.join(OUT, f'{name}-{depth}'), depth)
    st = rep['structure']
    checks = {c['check']: c for c in rep['validation']['checks']}

    # every structural check passes; nothing fails anywhere
    fails = [c for c in rep['validation']['checks'] if c['status'] == 'fail']
    assert not fails, fails
    for c in ('Contents entries land on their headings', 'Chapter headings carry their titles',
              'No screen holding only a label or title', 'No generated outline or inline contents page',
              'Start reading location'):
        assert checks[c]['status'] == 'ok', checks[c]
    if exp['outline']:
        assert checks['Chapter count matches the outline']['status'] == 'ok', \
            checks['Chapter count matches the outline']

    # the structure is the one the fixture was built with
    generated = 1 if st.get('contents_page_generated') else 0
    assert st['toc_source'] == ('outline' if exp['outline'] else 'detected')
    assert st['unmatched_toc'] == []
    assert st['parts'] == exp['parts']
    assert st['chapters'] == exp['chapters'] + generated
    assert st['sections'] == exp['sections']
    heads = json.load(open(os.path.join(OUT, f'{name}-{depth}', '_work', 'headings.json')))
    chapter_labels = [h['toc'] for h in heads if h['role'] == 'chapter' and h['id'] != 'gen-contents']
    assert [norm(x) for x in chapter_labels] == [norm(x) for x in exp['chapter_labels']]
    assert [norm(h['toc']) for h in heads if h['role'] == 'section'] == [norm(x) for x in exp['section_labels']]
    assert not st.get('toc_lines_unmatched')

    # front/main/back matter, start reading, word counts
    assert st['start_reading']
    assert classify_first_main(heads) == st['start_reading']
    assert (st['back_matter_share'] > 0) == (exp['back_units'] > 0)
    assert st['generated_pages_removed'] >= (1 if exp['outline'] else 0)

    # the preview found every opener, and no opener screen holds only a label or a title
    assert rep.get('lone_heading_screens') == []
    assert rep.get('preview_chapters') and os.path.exists(rep['preview_chapters'])

    # contents depth: sections appear in the NCX only with --toc-depth sections
    ncx_sections = count_ncx_sections(os.path.join(OUT, f'{name}-{depth}'))
    if depth == 'sections':
        assert ncx_sections == exp['sections']
    else:
        assert ncx_sections == 0


def classify_first_main(heads):
    return next(h['toc'] for h in heads if h['role'] in ('part', 'chapter') and h['matter'] == 'main')


def count_ncx_sections(out):
    """Sections in the finished AZW3's NCX: entries nested under a chapter (not under a Part)."""
    import glob
    import re
    import tempfile
    import zipfile
    azw3 = glob.glob(os.path.join(out, '*.azw3'))[0]
    tmp = tempfile.mkdtemp()
    rt = os.path.join(tmp, 'rt.epub')
    subprocess.run(['ebook-convert', azw3, rt], capture_output=True)
    with zipfile.ZipFile(rt) as z:
        ncx = z.read(next(n for n in z.namelist() if n.endswith('.ncx'))).decode('utf-8')
    shutil.rmtree(tmp, ignore_errors=True)
    heads = json.load(open(os.path.join(out, '_work', 'headings.json')))
    sections = {norm(h['toc']) for h in heads if h['role'] == 'section'}
    labels = [norm(x) for x in re.findall(r'<text>([^<]*)</text>', ncx)]
    return sum(1 for x in labels if x in sections)
