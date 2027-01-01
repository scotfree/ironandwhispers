"""Render the files The Game Crafter needs to print Iron and Whispers.

Run from the repo root:
    sim/.venv/bin/python misc/print/build.py            # everything
    sim/.venv/bin/python misc/print/build.py cards tiles

The map is twelve loose tiles, a location a tile, laid edge to edge. A folding
board for poker cards came first; it is in the git history before 2027-01-02.

Writes PNGs to misc/print/out/ (gitignored). Each piece is laid out as an HTML
page and rendered with headless Chrome at exactly the pixel size The Game
Crafter's template has, so the blackletter, the silhouettes in img/ and the
colours are the same ones the client and rules.html use. The rules are
rules.html itself, printed as a 5 x 8" booklet by Chrome and rasterised by PDFKit on a
Mac or pdftoppm elsewhere. Set CHROME to use a particular browser.

Every number on the tiles comes from maps/ and scenarios/; the deck from
data/cards.json, scenarios/baseline.json and data/decks.json.

Sizes come from https://www.thegamecrafter.com/api/tgc/products. All of them
are 300 dpi with an eighth of an inch of bleed on each side, and a safe zone
an eighth inside the cut.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = HERE / 'out'
CHROME = next((c for c in (os.environ.get('CHROME'),
                           '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                           shutil.which('google-chrome'), shutil.which('chromium'),
                           '/opt/pw-browsers/chromium') if c and Path(c).exists()), None)
# Chrome refuses to start sandboxed as root, which is how a container runs it.
CHROME_FLAGS = ['--headless=new', '--disable-gpu', '--virtual-time-budget=3000',
                *(['--no-sandbox'] if os.geteuid() == 0 else [])]

DPI = 300
BLEED = 38          # 1/8" — the cut line on every template
SAFE = 75           # 1/4" from the image edge — the dotted line

EMPIRE, REBELS, PRESENCE = '#6b3fa0', '#2e7d4f', '#f2c230'
INK, PAPER = '#22201d', '#efe7d7'
GOLD_INK, NIGHT = '#f4dea8', '#160e08'   # the title art's letters and their outline


def load(path):
    return json.loads((ROOT / path).read_text())


def load_map(map_id):
    """The map as a list of towns with their grid cell as x and y, read through
    the simulator's own loader, so there is one implementation of the grid."""
    sys.path.insert(0, str(ROOT))
    from sim.config import load_map as sim_load_map
    raw = load(f"maps/{map_id}.json")
    game_map = sim_load_map(map_id)
    by_id = {d['id']: dict(d, key=key) for key, d in raw['towns'].items()}
    towns = [dict(by_id[t.id], x=t.x, y=t.y) for t in game_map.towns]
    return dict(raw, towns=towns)


SCENARIO = load('scenarios/baseline.json')
MAP = load_map(SCENARIO['map'])
OTHER_MAP = load_map('twovalleys')      # on the back of the tiles
CARDS = load('data/cards.json')
DECK = SCENARIO['deck']
MIXED = load('data/decks.json')['mixed']
# Enough of each card to build either deck: the standard one, and the mixed
# deck the manual offers as a variant.
PRINTED = {t: max(DECK.get(t, 0), MIXED.get(t, 0)) for t in CARDS if t in DECK or t in MIXED}

FONT_CSS = f"""
@font-face {{
    font-family: 'UnifrakturCook';
    src: url('{(ROOT / 'fonts/UnifrakturCook-Bold.ttf').as_uri()}') format('truetype');
    font-weight: 700;
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ overflow: hidden; }}
.bl {{ font-family: 'UnifrakturCook', serif; font-weight: 700; }}
"""


def art_symbols():
    """The <symbol>s rules.html carries, generated there from img/*.svg.

    Reused rather than regenerated so the print files cannot drift from the
    manual. The strokes are written as 2px for a screen; scale them here.
    """
    html = (ROOT / 'rules.html').read_text()
    block = html.split('<!-- art:begin')[1].split('<!-- art:end')[0]
    block = block.split('-->', 1)[1]
    block = block.replace('stroke-width:2px', 'stroke-width:var(--art-sw,2px)')
    # The tiles stretch the location silhouettes to their own proportions.
    return block.replace('<symbol id="art-town"', '<symbol preserveAspectRatio="none" id="art-town"') \
                .replace('<symbol id="art-city"', '<symbol preserveAspectRatio="none" id="art-city"')


def page(width, height, body, css=''):
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
{FONT_CSS}
html, body {{ width: {width}px; height: {height}px; }}
{css}
</style></head><body>
<svg width="0" height="0" style="position:absolute">{art_symbols()}</svg>
{body}
</body></html>"""


def render(name, width, height, html, transparent=False):
    """Screenshot an HTML page at exactly width x height pixels."""
    OUT.mkdir(exist_ok=True)
    target = OUT / f'{name}.png'
    extra = ['--default-background-color=00000000'] if transparent else []
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 'page.html'
        src.write_text(html)
        subprocess.run([CHROME, *CHROME_FLAGS, '--hide-scrollbars',
                        '--force-device-scale-factor=1',
                        *extra, f'--window-size={width},{height}', f'--screenshot={target}',
                        src.as_uri()], check=True, capture_output=True)
    size = Image.open(target).size
    assert size == (width, height), f'{name}: rendered {size}, wanted {(width, height)}'
    print(f'  {target.relative_to(ROOT)}  {width}x{height}')
    return target


# ---- cards ---------------------------------------------------------------

# Drawn at a poker card's size and shrunk to the small one: two poker cards side
# by side are exactly as wide as a 5" tile.
CARD_W, CARD_H = 825, 1125
MINI_W, MINI_H = 600, 825

CARD_CSS = f"""
.card {{ position: relative; width: {CARD_W}px; height: {CARD_H}px; background: {PAPER}; }}
.title {{ position: absolute; top: 112px; width: 100%; text-align: center;
          font-size: 150px; line-height: 1; color: {REBELS}; }}
.disc {{ position: absolute; left: 50%; top: 560px; transform: translate(-50%, -50%);
         width: 500px; height: 500px; border-radius: 50%; background: {PRESENCE};
         border: 12px solid #ae8c17; display: flex; align-items: center; justify-content: center; }}
.value {{ font-size: 370px; line-height: 1; color: #000; transform: translateY(-18px); }}
.plus {{ font: bold 250px/1 Georgia, serif; vertical-align: 60px; margin-right: 10px; }}
.note {{ position: absolute; bottom: 205px; width: 100%; text-align: center;
         font: italic 46px/1.2 Georgia, serif; color: {INK}; }}
.corner {{ position: absolute; width: 120px; height: 120px; border-radius: 50%;
           background: {PRESENCE}; border: 5px solid #ae8c17; display: flex;
           align-items: center; justify-content: center; font-size: 80px; color: #000; }}
.corner span {{ transform: translateY(-6px); }}
.tl {{ left: 92px; top: 92px; }}
.br {{ right: 92px; bottom: 92px; transform: rotate(180deg); }}
"""


def card_face(card_type):
    presence = CARDS[card_type]['presence']
    note = 'a decoy, worth nothing' if presence == 0 else f'worth {presence} presence'
    body = f"""<div class="card">
  <div class="corner tl bl"><span>{presence}</span></div>
  <div class="corner br bl"><span>{presence}</span></div>
  <div class="title bl">Agent</div>
  <div class="disc"><div class="value bl"><span class="plus">+</span>{presence}</div></div>
  <div class="note">{note}</div>
</div>"""
    return page(CARD_W, CARD_H, body, CARD_CSS)


def card_back():
    """The Rebels' logo on their green, as on the face-down cards in the client."""
    size = 660
    body = f"""<div style="width:{CARD_W}px;height:{CARD_H}px;background:{REBELS};display:flex;
     align-items:center;justify-content:center">
  <svg width="{size}" height="{size}"><use href="#art-rebels"/></svg></div>"""
    return page(CARD_W, CARD_H, body)


def shrunk(html):
    """A poker card's page at the mini card's size. The bleed and the safe zone
    do not shrink with the card, so the drawing shrinks a little more than it does
    and the ground fills in round it."""
    scale = 0.68
    ground = REBELS if f'background:{REBELS}' in html else PAPER
    return html.replace('</style>', f'html, body {{ width: {MINI_W}px; height: {MINI_H}px; background: {ground}; }}'
                        f' body > div {{ zoom: {scale}; margin: {(MINI_H / scale - CARD_H) / 2}px 0 0 {(MINI_W / scale - CARD_W) / 2}px; }}</style>', 1)


def build_cards():
    print(f'cards (MiniDeck, {MINI_W}x{MINI_H})')
    for old in OUT.glob('card-*.png'):      # the counts are in the names
        old.unlink()
    for card_type, count in PRINTED.items():
        render(f'card-{card_type}-x{count}', MINI_W, MINI_H, shrunk(card_face(card_type)))
    render('card-back', MINI_W, MINI_H, shrunk(card_back()))
    extra = sum(PRINTED.values()) - sum(DECK.values())
    print(f'  {sum(PRINTED.values())} cards: the {sum(DECK.values())} of the standard deck, {extra} more for the mixed one')


# ---- tiles ---------------------------------------------------------------

TILE_SIZE, TILE_PRODUCT = 1575, 'QuarterBoard, 5 x 5"'
SLOT_W, SLOT_H = 555, 780       # a mini card, 1.75 x 2.5", with room to spare
PAD, SLOT_GAP = 24, 40
STROKE = 6                      # the silhouette's outline, in pixels at print size
TILE, SEAM = '#f1e9d6', '#b99f62'


def location(t, left, top, box_w, band, roof, foot):
    """One location: silhouette, name, facts, two card spaces and the troops.

    `band` is the height of the name, `roof` of the roofline above it, and
    `foot` of the troops' strip under the cards.

    The silhouettes put their walls at x = 3 and 117 of 120 and the shoulder,
    where roof meets wall, at y = 26 of 104; the highest point is near y = 6.
    Map the walls onto the box's sides and the roof into `roof` pixels above
    it, and clip off everything below the shoulder: the walls are the box.
    """
    sw, pad = STROKE, PAD
    box_h = band + SLOT_H + 2 * pad + foot
    sx, sy = box_w / 114, roof / 20
    art = 'art-city' if t['production'] > 0 else 'art-town'
    builds = (f'<span class="builds">builds {t["production"]}'
              f' <svg class="pawn" viewBox="0 0 24 32"><use href="#art-pawn"/></svg></span>'
              if t['production'] > 0 else '')
    roofline = f"""
    <clipPath id="roof-{t['id']}"><rect x="{-sw}" y="{-roof - sw}" width="{box_w + 2 * sw}" height="{roof + 2 * sw}"/></clipPath>
    <g clip-path="url(#roof-{t['id']})">
      <use href="#{art}" x="{-3 * sx}" y="{-26 * sy}" width="{120 * sx}" height="{104 * sy}"/>
    </g>"""
    return f"""
<div class="loc" style="left:{left}px;top:{top}px;width:{box_w}px;height:{box_h}px">
  <svg class="frame" width="{box_w}" height="{box_h}">
    <rect x="0" y="0" width="{box_w}" height="{box_h}"
          fill="var(--art-fill)" stroke="var(--art-stroke)" stroke-width="{sw}"/>{roofline}
  </svg>
  <div class="band" style="height:{band + pad}px">
    <span class="name bl">{t['label']}</span>
    <span class="facts">supply {t['supply']}{builds}</span>
  </div>
  <div class="slot down" style="left:{pad}px;top:{band + pad}px">face down</div>
  <div class="slot up" style="left:{pad + SLOT_W + SLOT_GAP}px;top:{band + pad}px">face up</div>
  <div class="troops" style="left:{pad}px;right:{pad}px;bottom:{pad}px;height:{foot - pad}px"><svg
    class="pawn" viewBox="0 0 24 32"><use href="#art-pawn"/></svg>troops</div>
</div>"""


def location_css(band):
    name_px = round(min(band * 0.72, 150))
    return f"""
body {{ --art-sw: {STROKE}px; }}
.loc {{ position: absolute; --art-fill: #fbfaf7; --art-stroke: {INK}; }}
.frame {{ position: absolute; left: 0; top: 0; overflow: visible; }}
.band {{ position: absolute; left: 0; right: 0; top: 0; display: flex; align-items: flex-end;
         justify-content: space-between; padding: 0 {PAD + 30}px {PAD // 2}px; }}
.name {{ font-size: {name_px}px; line-height: 1; color: {INK}; }}
.facts {{ font: italic {round(name_px * 0.42)}px/1 Georgia, serif; color: #6a6258; padding-bottom: 10px;
          margin-left: auto; margin-right: 36px; }}
.troops {{ position: absolute; border: 6px dashed #b6a6cb; border-radius: {band}px;
           background: #f3eff8; display: flex; align-items: center; justify-content: center; gap: 18px;
           font: italic {round(name_px * 0.42)}px/1 Georgia, serif; color: #9c8db3; }}
.troops .pawn {{ --art-fill: #ddd3ea; --art-stroke: #b6a6cb; width: 60px; height: 80px; }}
.builds {{ margin-left: 24px; color: {EMPIRE}; font-style: normal; font-weight: bold; }}
.pawn {{ width: {round(name_px * 0.36)}px; height: {round(name_px * 0.48)}px; vertical-align: -6px;
         --art-fill: {EMPIRE}; --art-stroke: #4a2b70; --art-sw: 2px; }}
.slot {{ position: absolute; width: {SLOT_W}px; height: {SLOT_H}px; border-radius: 36px;
         border: 6px dashed #b9b0a1; display: flex; align-items: center; justify-content: center;
         font: italic 54px Georgia, serif; color: #b9b0a1; }}
.slot.down {{ background: #dfece4; color: #8fb3a0; }}
"""


def tile_html(t):
    band, roof, foot = 170, 110, 170
    box_w = 2 * SLOT_W + SLOT_GAP + 2 * PAD
    box_h = band + SLOT_H + 2 * PAD + foot
    left, top = (TILE_SIZE - box_w) / 2, (TILE_SIZE - box_h + roof) / 2
    css = (f'body {{ position: relative; background: {TILE}; }}'
           + location_css(band)
           + f'.key {{ position: absolute; left: {SAFE + 20}px; top: {SAFE + 14}px;'
             f' font: bold 64px/1 Georgia, serif; color: {SEAM}; }}')
    body = (f'<div class="key">{t["key"]}</div>'
            + location(t, left, top, box_w, band, roof, foot))
    return page(TILE_SIZE, TILE_SIZE, body, css)


def build_tiles():
    """One tile a location: this map on the front, Two Valleys on the back.

    The letter in the corner is the location's key in the map's grid, so a
    layout can be rebuilt from its rows of letters.
    """
    assert len(OTHER_MAP['towns']) == len(MAP['towns']), 'the two maps no longer pair up'
    print(f'tiles ({TILE_PRODUCT}, {TILE_SIZE}x{TILE_SIZE})')
    for old in OUT.glob('tile-*.png'):
        old.unlink()
    for n, (front, back) in enumerate(zip(MAP['towns'], OTHER_MAP['towns']), 1):
        render(f'tile-{n:02}-front-{front["id"]}', TILE_SIZE, TILE_SIZE, tile_html(front))
        render(f'tile-{n:02}-back-{back["id"]}', TILE_SIZE, TILE_SIZE, tile_html(back))


# ---- box -----------------------------------------------------------------

BOX_W, BOX_H = 3675, 4575     # MediumStoutBox, 6.125 x 9 x 2.25"
# Fold lines measured from TGC's overlays/mediumstoutbox-{top,bottom}.png: the
# face as left, top, right, bottom, and how deep the side panels are.
LID, LID_DEPTH = (941, 937, 2733, 3637), 620
BASE, BASE_DEPTH = (979, 979, 2696, 3596), 620


def side_panels(face, depth, text, size):
    """The four side panels around a face, title reading the right way up.

    A panel hangs from the face's edge, so seen from outside its top is the
    fold: the panel above the face in the flat template reads upside down.
    """
    l, t, r, b = face
    cx, cy = (l + r) / 2, (t + b) / 2
    panels = [  # (centre x, centre y, rotation, type size)
        (cx, t - depth / 2, 180, size), (cx, b + depth / 2, 0, size),
        (l - depth / 2, cy, 90, size * 1.4), (r + depth / 2, cy, -90, size * 1.4)]
    return ''.join(
        f'<div class="side bl" style="left:{x}px;top:{y}px;font-size:{px}px;'
        f'transform:translate(-50%,-50%) rotate({turn}deg)">{text}</div>'
        for x, y, turn, px in panels)


BOX_CSS = f"""
body {{ position: relative; background: {NIGHT}; }}
.side {{ position: absolute; white-space: nowrap; color: {GOLD_INK}; line-height: 1;
         text-shadow: 0 0 30px #000, 0 0 12px #000; }}
.face {{ position: absolute; }}
"""


def build_box():
    print(f'box (MediumStoutBox, {BOX_W}x{BOX_H}, top and bottom)')
    l, t, r, b = LID
    art_px = r - l + 2 * 12           # a few pixels over each fold, never a gap
    art_top = b + 12 - art_px
    art = OUT / 'box-art-upscaled.png'
    OUT.mkdir(exist_ok=True)
    Image.open(ROOT / 'misc/iaw_square.png').convert('RGB').resize(
        (art_px, art_px), Image.LANCZOS).save(art)
    # The art is square and the lid is not: the title stands in the dark above it.
    top = (f'<img class="face" src="{art.as_uri()}" style="left:{l - 12}px;top:{art_top}px;'
           f'width:{art_px}px;height:{art_px}px">'
           f'<div class="face" style="left:{l - 12}px;top:{art_top}px;width:{art_px}px;height:420px;'
           f'background:linear-gradient({NIGHT}, {NIGHT}00)"></div>'
           f'<div class="face bl" style="left:{l}px;top:{t}px;width:{r - l}px;height:{art_top - t + 60}px;'
           f'display:flex;flex-direction:column;align-items:center;justify-content:center;'
           f'color:{GOLD_INK};line-height:0.95"><div style="font-size:400px">Iron</div>'
           f'<div style="font-size:150px">and</div><div style="font-size:340px">Whispers</div></div>'
           + side_panels(LID, LID_DEPTH, 'Iron and Whispers', 210))
    render('box-top', BOX_W, BOX_H, page(BOX_W, BOX_H, top, BOX_CSS))

    l, t, r, b = BASE
    cards = ', '.join(f"{n} worth {CARDS[c]['presence']}" for c, n in PRINTED.items())
    turns = sum(DECK.values()) // SCENARIO['hand_size']
    back = f"""
<div class="face" style="left:{l}px;top:{t}px;width:{r - l}px;height:{b - t}px;
     padding:260px 120px;color:{GOLD_INK};text-align:center;font-family:Georgia,serif">
  <div class="bl" style="font-size:190px;line-height:1.05">Iron and Whispers</div>
  <p style="font-size:64px;font-style:italic;margin:70px 0 150px">
    A game of occupation and sedition, for two players</p>
  <p style="font-size:62px;line-height:1.6">One side marches its troops in the open.<br>
    The other seeds agents in secret.<br>Whoever holds more presence in a place wins it.</p>
  <p style="font-size:52px;line-height:1.7;margin-top:180px;color:#c9b88a">
    2 players &middot; {turns} turns<br>
    {len(MAP['towns'])} two-sided location tiles, for two maps:<br>{MAP['label']} and {OTHER_MAP['label']}<br>
    {sum(PRINTED.values())} agent cards ({cards})<br>Troop tokens &middot; the rules</p>
</div>""" + side_panels(BASE, BASE_DEPTH, 'Iron and Whispers', 210)
    render('box-bottom', BOX_W, BOX_H, page(BOX_W, BOX_H, back, BOX_CSS))


# ---- rules ---------------------------------------------------------------

BOOKLET = (1575, 2475)   # TGC LargeBooklet: 5 x 8", stapled, with bleed
BOOKLET_CSS = """<style>@media print {
    /* The inner dotted line on the template, for a booklet thick enough to creep. */
    @page { size: 5.25in 8.25in; margin: 0.45in 0.54in 0.5in; }
    body { font-size: 8.5pt; line-height: 1.45; }
    h1 { font-size: 30pt; } h2 { font-size: 18pt; margin-top: 0; } h3 { font-size: 11.5pt; }
    .lead { font-size: 9.5pt; }
    .keystone { font-size: 8.5pt; margin: 12px 0; padding: 10px 14px; }
    .sides { display: block; }
    .side { margin-bottom: 14px; padding: 12px 16px; }
    .piece { grid-template-columns: 124px 1fr; gap: 14px; padding: 12px 0; }
    .piecetext h4 { font-size: 11pt; margin-bottom: 5px; } .piecetext p { margin-bottom: 7px; }
    table, caption { font-size: 8pt; } th { font-size: 7pt; } th, td { padding: 4px 6px; }
    footer { font-size: 7.5pt; }
    /* h2 carries its section number as a block inside it, and Chrome will break
       between the two, stranding "THREE" at the foot of a page. */
    h2 { break-inside: avoid; }
}</style>
</head>"""


def build_rules():
    """rules.html, printed by Chrome as a booklet, one PNG per page.

    The manual's own print stylesheet does the layout, written for A4; what is
    overridden is the paper, the type size and whatever needs a wide page. A
    stapled booklet's pages come in fours, so blank ones make up the last.
    """
    print(f'rules (LargeBooklet, {BOOKLET[0]}x{BOOKLET[1]} per page)')
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob('rules-p*.png'):
        old.unlink()
    html = (ROOT / 'rules.html').read_text()
    html = html.replace('</head>', BOOKLET_CSS, 1)
    pdf = OUT / 'rules.pdf'
    with tempfile.NamedTemporaryFile('w', suffix='.html', dir=ROOT, delete=False) as f:
        f.write(html)            # beside rules.html, so fonts/ resolves the same way
        src = Path(f.name)
    try:
        subprocess.run([CHROME, *CHROME_FLAGS, '--no-pdf-header-footer',
                        f'--print-to-pdf={pdf}', src.as_uri()],
                       check=True, capture_output=True)
    finally:
        src.unlink()
    if shutil.which('swift'):
        subprocess.run(['swift', str(HERE / 'pdf-pages.swift'), str(pdf), str(OUT),
                        str(BOOKLET[0]), str(BOOKLET[1])], check=True)
    else:
        subprocess.run(['pdftoppm', '-png', '-scale-to-x', str(BOOKLET[0]), '-scale-to-y',
                        str(BOOKLET[1]), str(pdf), str(OUT / 'rules-p')], check=True)
    pages = sorted(OUT.glob('rules-p*.png'))
    for p in pages:
        assert Image.open(p).size == BOOKLET, p
    printed = len(pages)
    while len(pages) % 4:
        pages.append(OUT / f'rules-p-{len(pages) + 1:02}-blank.png')
        Image.new('RGB', BOOKLET, 'white').save(pages[-1])
    print(f'  {OUT.relative_to(ROOT)}/rules-p*.png  {len(pages)} pages, {len(pages) - printed} of them blank')


# ---- shop ----------------------------------------------------------------

def build_shop():
    """The shop's logo (350x150, transparent) and ad (216x150)."""
    print('shop images')
    logo = f"""<div class="bl" style="width:350px;height:150px;display:flex;flex-direction:column;
        align-items:center;justify-content:center;color:{GOLD_INK};line-height:0.95;
        -webkit-text-stroke:2px {NIGHT};paint-order:stroke fill;text-shadow:0 0 6px #000">
      <div style="font-size:52px">Iron</div><div style="font-size:24px">and</div>
      <div style="font-size:52px">Whispers</div></div>"""
    html = page(350, 150, logo, 'html, body { background: transparent; }')
    target = render('shop-logo', 350, 150, html, transparent=True)
    assert Image.open(target).mode == 'RGBA', 'shop logo came out opaque'

    art = Image.open(ROOT / 'misc/iaw_square.png').convert('RGB')
    w, h = art.size
    crop_h = round(w * 150 / 216)
    top = round(h * 0.02)
    art.crop((0, top, w, top + crop_h)).resize((216, 150), Image.LANCZOS).save(OUT / 'shop-ad.png')
    print(f'  {(OUT / "shop-ad.png").relative_to(ROOT)}  216x150')


STEPS = {'cards': build_cards, 'tiles': build_tiles, 'box': build_box,
         'rules': build_rules, 'shop': build_shop}

if __name__ == '__main__':
    wanted = sys.argv[1:] or list(STEPS)
    for step in wanted:
        STEPS[step]()
