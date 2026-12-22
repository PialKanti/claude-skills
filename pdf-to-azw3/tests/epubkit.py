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


def layout_xml(pages, outline=''):
    """`pdftohtml -xml` output. pages: [[(text, top, size, bold)]] on 600x800 pages, body text in size 11.
    Lines are centred when shorter than 60 characters. outline: '<item page="2">…</item>' markup."""
    fonts, body = {}, ''
    for n, lines in enumerate(pages, 1):
        texts = ''
        for text, top, size, bold in lines:
            fid = fonts.setdefault((size, bold), len(fonts))
            width = min(480, int(len(text) * size * 0.45))
            left = 60 if len(text) > 60 else int(300 - width / 2)
            inner = f'<b>{text}</b>' if bold else text
            texts += f'<text top="{top}" left="{left}" width="{width}" height="{size + 2}" font="{fid}">{inner}</text>'
        body += f'<page number="{n}" height="800" width="600">@FONTS{n}@{texts}</page>'
    specs = ''.join(f'<fontspec id="{i}" size="{s}" family="{"Times-Bold" if b else "Times"}" color="#000"/>'
                    for (s, b), i in fonts.items())
    body = body.replace('@FONTS1@', specs)
    for n in range(2, len(pages) + 1):
        body = body.replace(f'@FONTS{n}@', '')
    if outline:
        body += f'<outline>{outline}</outline>'
    return f'<?xml version="1.0" encoding="UTF-8"?><pdf2xml>{body}</pdf2xml>'.encode()


def text_lines(n=12, top=120):
    """n full-width lines of body text for layout_xml()."""
    return [(body_text(14, f'Line {k} of the')[:90].ljust(70, 'x'), top + 16 * k, 11, False) for k in range(n)]
