"""Convert every fixture PDF with pdf2azw3.py and assert the structure checks pass: the layouts
of make_fixtures.py, and the five books of the 2.0.0 review (review_fixtures.py). The
conversions run side by side.

Needs calibre and poppler (run it in the Docker image: tools/run-in-docker.sh).
Output stays in tests/out/e2e/<fixture>/ for inspection (gitignored).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest
from bs4 import BeautifulSoup

from booklib import norm

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', 'scripts')
OUT = os.path.join(HERE, 'out', 'e2e')
sys.path.insert(0, os.path.join(HERE, 'fixtures'))
import make_fixtures  # noqa: E402
import review_fixtures  # noqa: E402

pytestmark = [pytest.mark.e2e,
              pytest.mark.skipif(not shutil.which('ebook-convert') or not shutil.which('pdftohtml'),
                                 reason='needs calibre and poppler')]

CASES = [(name, 'chapters') for name in make_fixtures.FIXTURES] + [('outline-nested', 'sections'),
                                                                    ('no-outline-titles', 'sections')]


REVIEW = [(name, 'chapters') for name in review_fixtures.NAMES]


@pytest.fixture(scope='session')
def reports(request):
    """(name, depth) -> a function returning its report.json. Converts what the selected tests need."""
    d = os.path.join(OUT, 'pdf')
    os.makedirs(d, exist_ok=True)
    wanted = {(i.callspec.params['name'], i.callspec.params['depth']) for i in request.session.items
              if 'reports' in getattr(i, 'fixturenames', ()) and hasattr(i, 'callspec')}
    pdfs = {name: make_fixtures.build(name, d) for name in make_fixtures.FIXTURES}
    review = review_fixtures.build_all(d)
    pdfs.update({name: path for name, (path, _) in review.items()})
    with ThreadPoolExecutor(max(1, min(6, (os.cpu_count() or 2) // 2))) as pool:
        jobs = {(n, dep): pool.submit(convert, pdfs[n], os.path.join(OUT, f'{n}-{dep}'), dep) for n, dep in wanted}
        get = {key: job.result for key, job in jobs.items()}
        yield get, {name: exp for name, (_, exp) in review.items()}


def convert(pdf, out, depth):
    shutil.rmtree(out, ignore_errors=True)
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'pdf2azw3.py'), pdf, '--out-dir', out,
                        '--toc-depth', depth], capture_output=True, text=True, timeout=1200)
    with open(out + '.log', 'w') as f:
        f.write(r.stdout + r.stderr)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return json.load(open(os.path.join(out, 'report.json')))


@pytest.mark.parametrize('name,depth', CASES, ids=[f'{n}-{d}' for n, d in CASES])
def test_fixture(reports, name, depth):
    exp = make_fixtures.expected(name)
    rep = reports[0][name, depth]()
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
    assert len(st.get('chapters_added', [])) == exp['chapters_added']
    check_against_pdf(checks)
    # each running head is gone: nothing but the heading itself reads like it
    if make_fixtures.FIXTURES[name].get('running_heads'):
        assert checks['Headings and running heads']['status'] == 'info'
        titles = [split[1] or split[0] for split in ((u['label'], u['title']) for u in
                                                     make_fixtures.FIXTURES[name]['units'] if u['label'] or u['title'])]
        texts = body_paragraphs(f'{name}-{depth}')
        for t in titles + exp['section_labels'] + [name.replace('-', ' ').upper()]:
            assert not [x for x in texts if t in x], t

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


def check_against_pdf(checks):
    assert checks['Headings and running heads']['status'] in ('ok', 'info'), checks['Headings and running heads']
    labels = checks['Chapter labels in the PDF have headings']
    assert labels['status'] in ('ok', 'info'), labels


def body_paragraphs(folder):
    """Paragraphs of the cleaned book from the start of the text on, contents lines left out."""
    out = []
    with zipfile.ZipFile(os.path.join(OUT, folder, '_work', 'fixed.epub')) as z:
        opf = z.read('content.opf').decode('utf-8')
        items = dict(re.findall(r'<item id="([^"]+)" href="([^"]+)"', opf))
        items.update({b: a for a, b in re.findall(r'<item href="([^"]+)" id="([^"]+)"', opf)})
        for ref in re.findall(r'<itemref idref="([^"]+)"', opf)[2:]:       # after the cover and the title page
            soup = BeautifulSoup(z.read(items[ref]), 'lxml')
            out += [' '.join(p.get_text().split()) for p in soup.find_all('p') if 'tocentry' not in p.get('class', [])]
    assert out
    return out


@pytest.mark.parametrize('name,depth', REVIEW, ids=[n for n, _ in REVIEW])
def test_review_book(reports, name, depth):
    """All five passed validation in 2.0.0; B, C and D had the wrong chapters."""
    rep, exp = reports[0][name, depth](), reports[1][name]
    st = rep['structure']
    assert rep['validation']['overall'] == 'ok', [c for c in rep['validation']['checks'] if c['status'] != 'ok']
    check_against_pdf({c['check']: c for c in rep['validation']['checks']})
    heads = json.load(open(os.path.join(OUT, f'{name}-{depth}', '_work', 'headings.json')))

    def labels(role):
        return [norm(h['toc']) for h in heads if h['role'] == role]
    assert st['toc_source'] == ('outline' if exp['outline'] else 'detected')
    assert st['unmatched_toc'] == [] and not st.get('chapters_added')
    assert labels('part') == [norm(x) for x in exp['parts']]
    assert labels('chapter') == [norm(x) for x in exp['chapter_labels']]
    assert labels('section') == [norm(x) for x in exp['section_labels']]
    assert norm(st['start_reading']) == norm(exp['start'])
    assert [norm(h['toc']) for h in heads if h['matter'] == 'back'] == [norm(x) for x in exp['back']]
    assert not [x for x in body_paragraphs(f'{name}-{depth}') if exp['head'] in x]
    assert rep.get('lone_heading_screens') == []


def classify_first_main(heads):
    return next(h['toc'] for h in heads if h['role'] in ('part', 'chapter') and h['matter'] == 'main')


def count_ncx_sections(out):
    """Sections in the finished AZW3's NCX: entries nested under a chapter (not under a Part)."""
    import glob
    import tempfile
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
