"""Build small unzipped EPUBs, shaped like calibre's PDF-input output, for unit tests."""
import os

HEAD = ('<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml"><head>'
        '<title>T</title><link rel="stylesheet" type="text/css" href="stylesheet.css"/></head>'
        '<body class="calibre">{}</body></html>')


def make_epub(folder, files, toc=(), title='Test Book'):
    """files: [(name, body_html)] in spine order. toc: [(label, src, [children])]."""
    os.makedirs(os.path.join(folder, 'META-INF'), exist_ok=True)
    with open(os.path.join(folder, 'mimetype'), 'w') as f:
        f.write('application/epub+zip')
    with open(os.path.join(folder, 'META-INF', 'container.xml'), 'w') as f:
        f.write('<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:'
                'container"><rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package'
                '+xml"/></rootfiles></container>')
    with open(os.path.join(folder, 'stylesheet.css'), 'w') as f:
        f.write('.calibre1{display:block}')
    for name, body in files:
        with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
            f.write(HEAD.format(body))
    man = ''.join(f'<item id="id{k}" href="{n}" media-type="application/xhtml+xml"/>' for k, (n, _) in enumerate(files))
    spine = ''.join(f'<itemref idref="id{k}"/>' for k in range(len(files)))
    with open(os.path.join(folder, 'content.opf'), 'w', encoding='utf-8') as f:
        f.write('<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" '
                'unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                f'<dc:title>{title}</dc:title><dc:identifier id="uid">x</dc:identifier></metadata>'
                f'<manifest>{man}<item id="css" href="stylesheet.css" media-type="text/css"/>'
                '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/></manifest>'
                f'<spine toc="ncx">{spine}</spine></package>')
    n = [0]

    def nav(entries):
        out = ''
        for label, src, kids in entries:
            n[0] += 1
            out += (f'<navPoint id="n{n[0]}" playOrder="{n[0]}"><navLabel><text>{label}</text></navLabel>'
                    f'<content src="{src}"/>{nav(kids)}</navPoint>')
        return out
    with open(os.path.join(folder, 'toc.ncx'), 'w', encoding='utf-8') as f:
        f.write('<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" '
                'version="2005-1"><head><meta name="dtb:uid" content="x"/></head><docTitle><text>T</text>'
                f'</docTitle><navMap>{nav(list(toc) or [("Start", files[0][0], [])])}</navMap></ncx>')
    return folder


def body_text(n=60, start='The'):
    words = ('river lantern ledger harbour orchard compass winter bridge market kettle letter storm garden '
             'archive workshop window').split()
    return start + ' ' + ' '.join(words[i % len(words)] for i in range(n)) + '.'
