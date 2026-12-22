#!/usr/bin/env python3
"""Build Kindle probe books that answer, on a real device, how the firmware
computes "Time left in chapter" and "Time left in book".

  python3 make_probe.py OUT_DIR        (needs calibre's ebook-convert)

Every probe has the same text, with very unequal, known word counts, so the
ratio of two readings tells the cases apart whatever the reader's speed:

  Front matter      300 words  (before the start-reading location)
  Chapter 1        6000 words  = 1.1 (600) + 1.2 (600) + 1.3 (4800)
  Chapter 2        6000 words  (no sections)
  Chapter 3        3000 words  (no sections)
  Notes            6000 words  (back matter)

Variants (only the contents / spine differ):
  probe-A-flat       NCX: Ch1, Ch2, Ch3, Notes                 (control)
  probe-B-nested     NCX: Ch1 > 1.1, 1.2, 1.3; Ch2; Ch3; Notes
  probe-C-parts      NCX: Part One > (Ch1 > 1.1..1.3, Ch2); Part Two > Ch3; Notes

A fourth variant (Notes as a non-linear spine item, linear="no") was tried as a
possible end-of-content marker and dropped: calibre's AZW3 writer makes every
spine item linear, so the device would see the same book as probe A.

Each probe sets a start-reading location (OPF guide type="text") at Chapter 1.
Every paragraph starts with a visible marker such as [1.3 p4] so the tester
always knows where they are.
"""
import os
import random
import shutil
import subprocess
import sys
import zipfile

WORDS = ('river lantern ledger harbour orchard compass winter bridge market kettle letter storm garden '
         'archive workshop window tide road bell ferry quiet patient narrow early careful distant heavy '
         'small bright crooked borrowed restless familiar carried measured repaired noticed counted '
         'followed explained questioned painted traded guarded described opened mended').split()


def text(n, tag, r):
    """About n words in paragraphs of ~120, each starting with a visible marker."""
    out, k, left = [], 1, n
    while left > 0:
        m = min(120, left)
        w = [r.choice(WORDS) for _ in range(m)]
        w[0] = w[0].capitalize()
        body = ' '.join(w)
        out.append(f'<p>[{tag} p{k}] {body}.</p>')
        k, left = k + 1, left - m
    return '\n'.join(out)


def page(title, body):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml">'
            f'<head><title>{title}</title><link rel="stylesheet" type="text/css" href="s.css"/></head>'
            f'<body>{body}</body></html>')


def build(variant, out_dir):
    r = random.Random(42)
    parts = variant == 'C'
    files = []   # (name, html, linear)
    files.append(('front.html', page('Front', '<h2 id="front">About this probe</h2>'
                                     '<p>Probe ' + variant + '. Front matter: about 300 words.</p>'
                                     + text(300, 'front', r)), True))
    if parts:
        files.append(('part1.html', page('Part One', '<h1 id="part1">Part One</h1><p>[part1] Opener.</p>'), True))
    files.append(('ch1.html', page('Chapter 1', '<h2 id="ch1">Chapter 1</h2>'
                                   '<h3 id="s11">1.1 Short section</h3>' + text(600, '1.1', r)
                                   + '<h3 id="s12">1.2 Short section</h3>' + text(600, '1.2', r)
                                   + '<h3 id="s13">1.3 Long section</h3>' + text(4800, '1.3', r)), True))
    files.append(('ch2.html', page('Chapter 2', '<h2 id="ch2">Chapter 2</h2>' + text(6000, 'ch2', r)), True))
    if parts:
        files.append(('part2.html', page('Part Two', '<h1 id="part2">Part Two</h1><p>[part2] Opener.</p>'), True))
    files.append(('ch3.html', page('Chapter 3', '<h2 id="ch3">Chapter 3</h2>' + text(3000, 'ch3', r)), True))
    files.append(('notes.html', page('Notes', '<h2 id="notes">Notes</h2>' + text(6000, 'notes', r)),
                  True))

    def np(i, label, src, kids=''):
        return (f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{label}</text></navLabel>'
                f'<content src="{src}"/>{kids}</navPoint>')
    c = iter(range(1, 100))
    if variant in ('B', 'C'):
        secs = (np(next(c), '1.1 Short section', 'ch1.html#s11') + np(next(c), '1.2 Short section', 'ch1.html#s12')
                + np(next(c), '1.3 Long section', 'ch1.html#s13'))
    else:
        secs = ''
    front = np(next(c), 'About this probe', 'front.html#front')
    if parts:
        ch1 = np(next(c), 'Chapter 1', 'ch1.html#ch1', secs)
        ch2 = np(next(c), 'Chapter 2', 'ch2.html#ch2')
        ch3 = np(next(c), 'Chapter 3', 'ch3.html#ch3')
        nav = (front + np(next(c), 'Part One', 'part1.html#part1', ch1 + ch2)
               + np(next(c), 'Part Two', 'part2.html#part2', ch3))
    else:
        nav = (front + np(next(c), 'Chapter 1', 'ch1.html#ch1', secs) + np(next(c), 'Chapter 2', 'ch2.html#ch2')
               + np(next(c), 'Chapter 3', 'ch3.html#ch3'))
    nav += np(next(c), 'Notes', 'notes.html#notes')
    title = {'A': 'Probe A flat', 'B': 'Probe B nested', 'C': 'Probe C parts'}[variant]
    ncx = ('<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
           '<head><meta name="dtb:uid" content="probe-' + variant + '"/></head>'
           f'<docTitle><text>{title}</text></docTitle><navMap>{nav}</navMap></ncx>')
    manifest = ''.join(f'<item id="f{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, (n, _, _) in
                       enumerate(files))
    spine = ''.join(f'<itemref idref="f{i}"{"" if lin else " linear=\"no\""}/>' for i, (_, _, lin) in
                    enumerate(files))
    opf = ('<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" '
           'unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/" '
           'xmlns:opf="http://www.idpf.org/2007/opf">'
           f'<dc:title>{title}</dc:title><dc:creator opf:role="aut">pdf-to-azw3 probe</dc:creator>'
           f'<dc:language>en</dc:language><dc:identifier id="uid">probe-{variant}</dc:identifier></metadata>'
           f'<manifest>{manifest}<item id="css" href="s.css" media-type="text/css"/>'
           '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/></manifest>'
           f'<spine toc="ncx">{spine}</spine>'
           '<guide><reference type="text" title="Start" href="ch1.html#ch1"/></guide></package>')
    css = 'h1,h2{page-break-before:always;text-align:center}h3{font-weight:bold}p{text-indent:1.5em;margin:0}'
    epub = os.path.join(out_dir, f'probe-{variant}.epub')
    with zipfile.ZipFile(epub, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip', compress_type=zipfile.ZIP_STORED)
        z.writestr('META-INF/container.xml', '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile '
                   'full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
                   compress_type=zipfile.ZIP_DEFLATED)
        z.writestr('content.opf', opf, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr('toc.ncx', ncx, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr('s.css', css, compress_type=zipfile.ZIP_DEFLATED)
        for n, html, _ in files:
            z.writestr(n, html, compress_type=zipfile.ZIP_DEFLATED)
    name = {'A': 'flat', 'B': 'nested', 'C': 'parts'}[variant]
    azw3 = os.path.join(out_dir, f'probe-{variant}-{name}.azw3')
    subprocess.run(['ebook-convert', epub, azw3, '--output-profile', 'kindle', '--no-inline-toc'],
                   check=True, capture_output=True)
    return azw3


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else 'probe-out'
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    for v in 'ABC':
        print(build(v, out))


if __name__ == '__main__':
    main()
