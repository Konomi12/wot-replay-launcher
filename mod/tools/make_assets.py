#!/usr/bin/env python3
"""Builds the bitmap fonts and panel textures used by the in-game list.

The game's own bitmap fonts only have Latin and Cyrillic glyphs and pick them
through the Windows code page, so Polish letters come out wrong. Every font here
uses plain ASCII codes only: one page for ASCII and further pages in which the
ASCII codes stand for accented and Cyrillic letters (see PAGES).
"""
import json, os, sys
from PIL import Image, ImageDraw, ImageFont

FONT = sys.argv[1] if len(sys.argv) > 1 else '/usr/share/fonts/TTF/OpenSans-CondensedSemiBold.ttf'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'res', 'gui', 'replay_browser')
FONTS = os.path.join(OUT, '..', '..', 'system', 'fonts')
RES = 'gui/replay_browser/'
SIZES = (14, 17, 20, 24, 29, 35, 44)
PAGES = [
    ''.join(map(chr, range(0x21, 0x7F))),
    'ĄĆĘŁŃÓŚŹŻąćęłńóśźżÄÖÜäöüßÀÂÇÈÉÊËÎÏÔŒÙÛàâçèéêëîïôœùûÁÍÑÚáíñúČĎĚŇŘŠŤŮÝŽčďěňřšťůýžŐőŰűØøÅå·–—…’×',
    ''.join(map(chr, range(0x410, 0x450))) + 'ЁёІіЇїЄєҐґ',
]
assert all(len(p) <= 94 for p in PAGES), [len(p) for p in PAGES]


def font(size, page, chars):
    f = ImageFont.truetype(FONT, size)
    asc, desc = f.getmetrics()
    h = asc + desc
    space = max(1, round(f.getlength(' ')))
    adv = [max(1, round(f.getlength(c))) for c in chars]
    pad = 2
    w = 256
    while True:
        x = y = pad
        pos = []
        for a in [space] + adv:
            if x + a + pad * 2 > w:
                x, y = pad, y + h + pad * 2
            pos.append((x, y))
            x += a + pad * 2
        H = 32
        while H < y + h + pad:
            H *= 2
        if H <= w:
            break
        w *= 2
    mask = Image.new('L', (w, H), 0)
    d = ImageDraw.Draw(mask)
    for c, (x, y) in zip(chars, pos[1:]):
        d.text((x, y), c, font=f, fill=255)
    img = Image.new('RGBA', (w, H), (255, 255, 255, 0))
    img.putalpha(mask)
    name = 'f%d_%d' % (size, page)
    img.save(os.path.join(OUT, name + '.png'))
    n = 95
    pos += [pos[0]] * (n - len(pos))
    widths = [space] + adv + [space] * (n - 1 - len(adv))
    with open(os.path.join(FONTS, 'replay_browser_' + name + '.font'), 'w') as o:
        o.write('''<root>
	<creation>
		<sourceFont> ReplayBrowser </sourceFont>
		<sourceFontSize> %d </sourceFontSize>
		<startChar> 32 </startChar>
		<endChar> 126 </endChar>
	</creation>
	<generated>
		<map> %s%s.png </map>
		<mapDimensions> %.6f %.6f </mapDimensions>
		<maxWidth> %d </maxWidth>
		<height> %d </height>
		<uvs> %s </uvs>
		<widths> %s </widths>
	</generated>
</root>
''' % (-size, RES, name, w, H, max(widths), h,
       ''.join('%04x%04x' % p for p in pos), ''.join('%04x' % x for x in widths)))
    return {'h': h, 'w': widths}


def flat(name, rgba, size=(4, 4)):
    Image.new('RGBA', size, rgba).save(os.path.join(OUT, name + '.png'))


for d in (OUT, FONTS):
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if not f.endswith('.txt'):
            os.remove(os.path.join(d, f))
metrics = {str(s): [font(s, i, p) for i, p in enumerate(PAGES)] for s in SIZES}
with open(os.path.join(OUT, 'fonts.json'), 'w') as o:
    json.dump({'pages': PAGES, 'sizes': metrics}, o)
flat('back', (14, 15, 13, 244))
flat('card', (39, 42, 36, 255))
flat('hover', (222, 168, 74, 255))
flat('shade', (10, 11, 9, 120))
flat('button', (74, 60, 34, 255))
flat('button_off', (36, 38, 33, 255))
flat('panel', (14, 15, 13, 205))
flat('track', (92, 94, 84, 255))
flat('mark_start', (240, 237, 226, 255))


def bar(name, colour):
    """A bar with round ends: two caps and a body that can be stretched."""
    circle = Image.new('L', (256, 256), 0)
    ImageDraw.Draw(circle).ellipse((0, 0, 255, 255), fill=255)
    circle = circle.resize((32, 32), Image.LANCZOS)
    img = Image.new('RGBA', (32, 32), colour + (255,))
    img.putalpha(circle)
    img.crop((0, 0, 32, 16)).save(os.path.join(OUT, name + '_top.png'))
    img.crop((0, 16, 32, 32)).save(os.path.join(OUT, name + '_bottom.png'))
    flat(name, colour + (255,))


bar('dealt', (104, 196, 84))
bar('received', (226, 72, 56))

# a kill: crosshair over a burst; replace it with res_mods/<version>/gui/replay_browser/kill.png
img = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.ellipse((56, 56, 456, 456), fill=(20, 20, 18, 255))
d.ellipse((92, 92, 420, 420), outline=(255, 255, 255, 255), width=40)
for box in ((236, 16, 276, 150), (236, 362, 276, 496), (16, 236, 150, 276), (362, 236, 496, 276)):
    d.rectangle(box, fill=(255, 255, 255, 255))
d.ellipse((206, 206, 306, 306), fill=(226, 72, 56, 255))
img.resize((64, 64), Image.LANCZOS).save(os.path.join(OUT, 'kill.png'))
