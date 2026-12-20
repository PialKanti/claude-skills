#!/usr/bin/env python3
"""Render a Kindle-style preview of an AZW3: sample screens at the device's size.

  python3 preview.py book.azw3 sheet.png [--device kindle10] [--pages-dir DIR]

Amazon's Kindle Previewer only runs on Windows and macOS, so this lays the book
out with calibre's renderer at the device's physical screen size, greyscales it,
picks representative screens (cover, contents, first chapter, figures, a text
page) and draws them in Kindle frames on one sheet. The single screens are also
saved as PNGs so they can be looked at one by one.

Differences from a real Kindle: the Kindle uses its own font (Bookerly by
default) and its own pagination, so line and page breaks differ slightly.
"""
import argparse
import os
import re
import shutil
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont, ImageOps

# name: (label, width_px, height_px, screen width in inches)
DEVICES = {
    'kindle10': ('Kindle 10th gen, 6"', 600, 800, 3.6),
    'kindle11': ('Kindle 11th gen, 6"', 1072, 1448, 3.6),
    'paperwhite4': ('Paperwhite 10th gen, 6"', 1072, 1448, 3.6),
    'paperwhite5': ('Paperwhite 11th/12th gen, 6.8-7"', 1236, 1648, 4.1),
    'oasis': ('Oasis, 7"', 1264, 1680, 4.2),
    'scribe': ('Scribe, 10.2"', 1860, 2480, 6.1),
}
ENV = dict(os.environ, QT_QPA_PLATFORM='offscreen', QTWEBENGINE_CHROMIUM_FLAGS='--no-sandbox')
FONT_DIR = '/usr/share/fonts/truetype/dejavu/'


def font(name, size):
    try:
        return ImageFont.truetype(FONT_DIR + name, size)
    except OSError:
        return ImageFont.load_default()


def page_texts(pdf):
    out = subprocess.run(['pdftotext', pdf, '-'], capture_output=True, text=True).stdout
    return out.split('\f')


def image_pages(pdf):
    out = subprocess.run(['pdfimages', '-list', pdf], capture_output=True, text=True).stdout.splitlines()[2:]
    pages = []
    for line in out:
        parts = line.split()
        if parts and parts[0].isdigit():
            pages.append(int(parts[0]))
    return sorted(set(pages))


def choose_pages(texts, imgs):
    n = len(texts)
    picks = [(1, 'Cover')]
    toc = next((i + 1 for i, t in enumerate(texts[:40]) if re.search(r'^\s*(CONTENTS|Contents|TABLE OF CONTENTS)\s*$', t, re.M)), None)
    if toc:
        picks.append((toc, 'Table of contents'))
    start = (toc or 2) + 1
    chap = next((i + 1 for i, t in enumerate(texts) if i + 1 >= start and
                 re.search(r'^\s*(CHAPTER 1|CHAPTER ONE|CHAPTER I|Chapter 1|PROLOGUE|INTRODUCTION)\s*$', t, re.M)), None)
    if chap:
        picks.append((chap, 'Chapter opening'))
    first_body = chap or start
    front = [p for p in imgs if 1 < p < first_body]
    if front:
        picks.append((front[0], 'Title page'))
    figs = [p for p in imgs if p > first_body and p not in [x for x, _ in picks]]
    if figs:
        step = max(1, len(figs) // 3)
        for p in figs[::step][:3]:
            picks.append((p, 'Figure'))
    mid = n // 2
    if all(abs(mid - p) > 3 for p, _ in picks):
        picks.append((mid, 'Body text'))
    return sorted(picks[:7])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('book')
    ap.add_argument('sheet')
    ap.add_argument('--device', default='kindle10', choices=DEVICES)
    ap.add_argument('--pages-dir')
    a = ap.parse_args()
    label, W, H, inch_w = DEVICES[a.device]
    inch_h = inch_w * H / W

    tmp = tempfile.mkdtemp()
    pdf = os.path.join(tmp, 'preview.pdf')
    subprocess.run(['ebook-convert', a.book, pdf, '--custom-size', f'{inch_w}x{inch_h:.2f}', '--unit', 'inch',
                    '--pdf-default-font-size', '15', '--pdf-serif-family', 'DejaVu Serif',
                    '--pdf-page-margin-left', '14', '--pdf-page-margin-right', '14',
                    '--pdf-page-margin-top', '16', '--pdf-page-margin-bottom', '16'],
                   capture_output=True, env=ENV, timeout=900)
    if not os.path.exists(pdf):
        raise SystemExit('Preview render failed (calibre PDF output needs Qt WebEngine)')
    texts = page_texts(pdf)
    picks = choose_pages(texts, image_pages(pdf))

    pages_dir = a.pages_dir or os.path.join(os.path.dirname(os.path.abspath(a.sheet)), '_work', 'preview_pages')
    os.makedirs(pages_dir, exist_ok=True)
    shots = []
    for p, name in picks:
        base = os.path.join(pages_dir, f'screen-{p:04d}')
        subprocess.run(['pdftoppm', '-f', str(p), '-l', str(p), '-scale-to-x', str(W), '-scale-to-y', str(H),
                        '-gray', '-png', '-singlefile', pdf, base])
        if os.path.exists(base + '.png'):
            shots.append((base + '.png', f'{name} (screen {p})'))

    # Sheet: shots drawn at 600 px wide in Kindle frames, 4 per row
    sw = 600
    sh = int(sw * H / W)
    bl, bt, bb = 44, 48, 96
    dw, dh = sw + 2 * bl, sh + bt + bb
    cols = min(4, len(shots) + 1)
    rows = (len(shots) + 1 + cols - 1) // cols
    gap = 50
    SW = cols * dw + (cols + 1) * gap
    SH = 150 + rows * (dh + 60 + gap)
    sheet = Image.new('RGB', (SW, SH), (236, 233, 226))
    d = ImageDraw.Draw(sheet)
    F, FB, FS = font('DejaVuSans.ttf', 26), font('DejaVuSans-Bold.ttf', 40), font('DejaVuSans.ttf', 24)
    d.text((gap, 40), f'Preview on {label} ({W}x{H}, greyscale)', font=FB, fill=(30, 30, 30))
    d.text((gap, 95), 'Rendered with calibre at the device screen size. The Kindle uses its own font '
                      '(Bookerly by default), so line breaks differ slightly.', font=FS, fill=(90, 90, 90))
    for k, (png, cap) in enumerate(shots):
        x = gap + (k % cols) * (dw + gap)
        y = 150 + (k // cols) * (dh + 60 + gap)
        d.rounded_rectangle([x, y, x + dw, y + dh], radius=34, fill=(28, 28, 30))
        im = Image.open(png).convert('L').resize((sw, sh), Image.LANCZOS)
        im = ImageOps.colorize(im, black=(20, 20, 20), white=(228, 226, 218))
        sheet.paste(im, (x + bl, y + bt))
        d.text((x + dw / 2, y + dh - bb / 2), 'kindle', font=F, fill=(150, 150, 150), anchor='mm')
        d.text((x + dw / 2, y + dh + 30), cap, font=F, fill=(40, 40, 40), anchor='mm')
    k = len(shots)
    x = gap + (k % cols) * (dw + gap)
    y = 150 + (k // cols) * (dh + 60 + gap)
    notes = ['About this preview', '', f'{len(texts) - 1} screens at medium', 'font size', '',
             'Screens saved one by one in', os.path.basename(pages_dir)]
    for j, t in enumerate(notes):
        d.text((x + 20, y + 40 + j * 42), t, font=FB if j == 0 else F, fill=(40, 40, 40))
    os.makedirs(os.path.dirname(os.path.abspath(a.sheet)), exist_ok=True)
    sheet.save(a.sheet)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f'preview: {a.sheet} ({len(shots)} screens, {len(texts) - 1} total)')
    for png, cap in shots:
        print(' ', cap, png)


if __name__ == '__main__':
    main()
