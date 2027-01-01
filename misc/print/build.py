"""Render the files The Game Crafter needs to print Iron and Whispers.

Run from the repo root:
    sim/.venv/bin/python misc/print/build.py            # everything
    sim/.venv/bin/python misc/print/build.py cards board

The map comes two ways, and a printed game uses one of them: `board` is the
folding board, for the poker `cards`; `tiles` is twelve loose tiles and a deck
of small cards to go with them.

Writes PNGs to misc/print/out/ (gitignored). Each piece is laid out as an HTML
page and rendered with headless Chrome at exactly the pixel size The Game
Crafter's template has, so the blackletter, the silhouettes in img/ and the
colours are the same ones the client and rules.html use. The rules are
rules.html itself, printed to Letter by Chrome and rasterised by PDFKit on a
Mac or pdftoppm elsewhere. Set CHROME to use a particular browser.

Every number on the board comes from maps/ and scenarios/; the deck from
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

# The 20" board, because the 18" QuadFoldBoard (5475px) leaves 0.48" above two
# poker cards for a location's name and no room for its roofline.
BOARD, BOARD_PRODUCT = 6075, 'LargeQuadFoldBoard, 20 x 20"'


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
    # The board stretches the location silhouettes to its own proportions.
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

CARD_W, CARD_H = 825, 1125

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


def build_cards():
    print('cards (PokerDeck, 825x1125)')
    for old in OUT.glob('card-*.png'):      # the counts are in the names
        old.unlink()
    for card_type, count in PRINTED.items():
        render(f'card-{card_type}-x{count}', CARD_W, CARD_H, card_face(card_type))
    render('card-back', CARD_W, CARD_H, card_back())
    extra = sum(PRINTED.values()) - sum(DECK.values())
    print(f'  {sum(PRINTED.values())} cards: the {sum(DECK.values())} of the standard deck, {extra} more for the mixed one')


# ---- board ---------------------------------------------------------------

SLOT_W, SLOT_H = 780, 1080      # a poker card, 2.6 x 3.6", with room to spare
PAD, SLOT_GAP = 24, 40
STROKE = 6                      # the silhouette's outline, in pixels at print size
TILE, SEAM = '#f1e9d6', '#b99f62'


def location(t, left, top, box_w, band, roof, slot_w, slot_h, foot=0):
    """One location: silhouette, name, facts, two card spaces and the troops.

    The troops stand beside the name, or under the cards when `foot` gives
    them a height there.

    The silhouettes put their walls at x = 3 and 117 of 120 and the shoulder,
    where roof meets wall, at y = 26 of 104; the highest point is near y = 6.
    Map the walls onto the box's sides and the roof into `roof` pixels above
    it, and clip off everything below the shoulder: the walls are the box.
    """
    sw, pad = STROKE, PAD
    box_h = band + slot_h + 2 * pad + foot
    sx, sy = box_w / 114, roof / 20
    art = 'art-city' if t['production'] > 0 else 'art-town'
    builds = (f'<span class="builds">builds {t["production"]}'
              f' <svg class="pawn" viewBox="0 0 24 32"><use href="#art-pawn"/></svg></span>'
              if t['production'] > 0 else '')
    troops = '<span class="troops"><svg class="pawn" viewBox="0 0 24 32"><use href="#art-pawn"/></svg>troops</span>'
    roofline = '' if roof == 0 else f"""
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
    {'' if foot else troops}
  </div>
  <div class="slot down" style="left:{pad}px;top:{band + pad}px">face down</div>
  <div class="slot up" style="left:{pad + slot_w + SLOT_GAP}px;top:{band + pad}px">face up</div>
  {f'<div class="foot" style="left:{pad}px;right:{pad}px;bottom:{pad}px;height:{foot - pad}px">{troops}</div>' if foot else ''}
</div>"""


def location_css(band, slot_w, slot_h):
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
.troops {{ width: 520px; height: {band - 30}px; border: 6px dashed #b6a6cb; border-radius: {band}px;
           background: #f3eff8; display: flex; align-items: center; justify-content: center; gap: 18px;
           font: italic {round(name_px * 0.42)}px/1 Georgia, serif; color: #9c8db3; }}
.foot {{ position: absolute; }}
.foot .troops {{ width: 100%; height: 100%; }}
.troops .pawn {{ --art-fill: #ddd3ea; --art-stroke: #b6a6cb; width: 60px; height: 80px; }}
.builds {{ margin-left: 24px; color: {EMPIRE}; font-style: normal; font-weight: bold; }}
.pawn {{ width: {round(name_px * 0.36)}px; height: {round(name_px * 0.48)}px; vertical-align: -6px;
         --art-fill: {EMPIRE}; --art-stroke: #4a2b70; --art-sw: 2px; }}
.slot {{ position: absolute; width: {slot_w}px; height: {slot_h}px; border-radius: 36px;
         border: 6px dashed #b9b0a1; display: flex; align-items: center; justify-content: center;
         font: italic 54px Georgia, serif; color: #b9b0a1; }}
.slot.down {{ background: #dfece4; color: #8fb3a0; }}
"""


BOARD_SAFE = 112                # the board template's dotted line is further in than a card's


def board_html(size):
    """The map as tiles that touch, each with room for both piles.

    Touching is the connection, as in the client, so there are no roads. The
    tiles are wider than they are tall, because two poker cards side by side
    are. The folds cross at the centre: the horizontal one falls on the seam
    between rows two and three; the vertical one runs down the middle column,
    so each location has the gap between its two card spaces on its centre line.
    """
    towns = MAP['towns']
    cols = max(t['x'] for t in towns) + 1
    rows = max(t['y'] for t in towns) + 1
    inner = size - 2 * BOARD_SAFE
    cell_w, cell_h = inner / cols, inner / rows
    pad = PAD
    box_w = 2 * SLOT_W + SLOT_GAP + 2 * pad
    gap_v = 30                                   # the least tile left showing above and below
    room = cell_h - gap_v - SLOT_H - 2 * pad     # what is left for the name and the roofline
    band = min(190, room)                        # the name, inside the walls
    roof = max(0, min(140, room - band))         # the silhouette's roofline, above them
    box_h = band + SLOT_H + 2 * pad
    assert band >= 100, f'{size}px board leaves a {band}px name band'

    def centre(t):
        return BOARD_SAFE + (t['x'] + 0.5) * cell_w, BOARD_SAFE + (t['y'] + 0.5) * cell_h

    tiles = ''.join(
        f'<rect x="{BOARD_SAFE + t["x"] * cell_w}" y="{BOARD_SAFE + t["y"] * cell_h}" width="{cell_w}" height="{cell_h}"/>'
        for t in towns)

    locations = ''.join(
        location(t, centre(t)[0] - box_w / 2, centre(t)[1] - (box_h - roof) / 2, box_w, band, roof, SLOT_W, SLOT_H)
        for t in towns)
    css = f"""
body {{ position: relative; background: #e6e4dc; }}
.tiles {{ position: absolute; left: 0; top: 0; }}
.tiles rect {{ fill: {TILE}; stroke: {SEAM}; stroke-width: 10; }}
""" + location_css(band, SLOT_W, SLOT_H)
    body = (f'<svg class="tiles" width="{size}" height="{size}">{tiles}</svg>'
            + locations)
    return page(size, size, body, css), band


def build_board():
    html, band = board_html(BOARD)
    print(f'board ({BOARD_PRODUCT}, {BOARD}x{BOARD}; name band {band}px = {band / DPI:.2f}")')
    render('board', BOARD, BOARD, html)


# ---- loose tiles, the alternative to the folding board ---------------------

# Two poker cards side by side are exactly as wide as a 5" tile, so the loose
# tiles go with the small deck.
TILE_SIZE, TILE_PRODUCT = 1575, 'QuarterBoard, 5 x 5"'
MINI_W, MINI_H = 600, 825
MINI_SLOT_W, MINI_SLOT_H = 555, 780          # a mini card, 1.75 x 2.5", with room to spare


def tile_html(t):
    band, roof, foot = 170, 110, 170
    box_w = 2 * MINI_SLOT_W + SLOT_GAP + 2 * PAD
    box_h = band + MINI_SLOT_H + 2 * PAD + foot
    left, top = (TILE_SIZE - box_w) / 2, (TILE_SIZE - box_h + roof) / 2
    css = (f'body {{ position: relative; background: {TILE}; }}'
           + location_css(band, MINI_SLOT_W, MINI_SLOT_H)
           + f'.key {{ position: absolute; left: {SAFE + 20}px; top: {SAFE + 14}px;'
             f' font: bold 64px/1 Georgia, serif; color: {SEAM}; }}')
    body = (f'<div class="key">{t["key"]}</div>'
            + location(t, left, top, box_w, band, roof, MINI_SLOT_W, MINI_SLOT_H, foot))
    return page(TILE_SIZE, TILE_SIZE, body, css)


def shrunk(html):
    """A poker card's page at the mini card's size. The bleed and the safe zone
    do not shrink with the card, so the drawing shrinks a little more than it does
    and the ground fills in round it."""
    scale = 0.68
    ground = REBELS if f'background:{REBELS}' in html else PAPER
    return html.replace('</style>', f'html, body {{ width: {MINI_W}px; height: {MINI_H}px; background: {ground}; }}'
                        f' body > div {{ zoom: {scale}; margin: {(MINI_H / scale - CARD_H) / 2}px 0 0 {(MINI_W / scale - CARD_W) / 2}px; }}</style>', 1)


def build_tiles():
    """One tile a location: this map on the front, Two Valleys on the back.

    The letter in the corner is the location's key in the map's grid, so a
    layout can be rebuilt from its rows of letters.
    """
    other = load_map('twovalleys')
    assert len(other['towns']) == len(MAP['towns']), 'the two maps no longer pair up'
    print(f'tiles ({TILE_PRODUCT}, {TILE_SIZE}x{TILE_SIZE}) and small cards (MiniDeck, {MINI_W}x{MINI_H})')
    for old in [*OUT.glob('tile-*.png'), *OUT.glob('mini-*.png')]:
        old.unlink()
    for n, (front, back) in enumerate(zip(MAP['towns'], other['towns']), 1):
        render(f'tile-{n:02}-front-{front["id"]}', TILE_SIZE, TILE_SIZE, tile_html(front))
        render(f'tile-{n:02}-back-{back["id"]}', TILE_SIZE, TILE_SIZE, tile_html(back))
    for card_type, count in PRINTED.items():
        render(f'mini-{card_type}-x{count}', MINI_W, MINI_H, shrunk(card_face(card_type)))
    render('mini-back', MINI_W, MINI_H, shrunk(card_back()))


# ---- box -----------------------------------------------------------------

BOX = 5925
# Fold lines measured from TGC's overlays/largestoutbox-{top,bottom}.png.
LID_FACE, LID_SIDE = (1294, 4629), 373       # top face span; outer edge of the side panels
BASE_FACE, BASE_SIDE = (1329, 4595), 409


def side_panels(face, side, text, size):
    """The four side panels around a face, title reading the right way up.

    A panel hangs from the face's edge, so seen from outside its top is the
    fold: the panel above the face in the flat template reads upside down.
    """
    a, b = face
    mid, depth = (a + b) / 2, a - side
    panels = [  # (centre x, centre y, rotation)
        (mid, side + depth / 2, 180), (mid, b + depth / 2, 0),
        (side + depth / 2, mid, 90), (b + depth / 2, mid, -90)]
    return ''.join(
        f'<div class="side bl" style="left:{x}px;top:{y}px;font-size:{size}px;'
        f'transform:translate(-50%,-50%) rotate({r}deg)">{text}</div>'
        for x, y, r in panels)


BOX_CSS = f"""
body {{ position: relative; background: {NIGHT}; }}
.side {{ position: absolute; white-space: nowrap; color: {GOLD_INK}; line-height: 1;
         text-shadow: 0 0 30px #000, 0 0 12px #000; }}
.face {{ position: absolute; }}
"""


def build_box():
    print(f'box (LargeStoutBox, {BOX}x{BOX}, top and bottom)')
    a, b = LID_FACE
    art_px = b - a + 2 * 12           # a few pixels over each fold, never a gap
    art = OUT / 'box-art-upscaled.png'
    OUT.mkdir(exist_ok=True)
    Image.open(ROOT / 'misc/iaw_square.png').convert('RGB').resize(
        (art_px, art_px), Image.LANCZOS).save(art)
    top = (f'<img class="face" src="{art.as_uri()}" style="left:{a - 12}px;top:{a - 12}px;'
           f'width:{art_px}px;height:{art_px}px">'
           + side_panels(LID_FACE, LID_SIDE, 'Iron and Whispers', 380))
    render('box-top', BOX, BOX, page(BOX, BOX, top, BOX_CSS))

    a, b = BASE_FACE
    cards = ', '.join(f"{n} worth {CARDS[t]['presence']}" for t, n in PRINTED.items())
    turns = sum(DECK.values()) // SCENARIO['hand_size']
    back = f"""
<div class="face" style="left:{a}px;top:{a}px;width:{b - a}px;height:{b - a}px;
     padding:300px 260px;color:{GOLD_INK};text-align:center;font-family:Georgia,serif">
  <div class="bl" style="font-size:330px;line-height:1.05">Iron and Whispers</div>
  <p style="font-size:110px;font-style:italic;margin:90px 0 160px">
    A game of occupation and sedition, for two players</p>
  <p style="font-size:92px;line-height:1.6">One side marches its troops in the open.<br>
    The other seeds agents in secret.<br>Whoever holds more presence in a place wins it.</p>
  <p style="font-size:80px;line-height:1.6;margin-top:200px;color:#c9b88a">
    2 players &middot; {turns} turns<br>
    A folding board of {len(MAP['towns'])} locations<br>{sum(PRINTED.values())} agent cards
    ({cards})<br>Troop tokens &middot; the rules</p>
</div>""" + side_panels(BASE_FACE, BASE_SIDE, 'Iron and Whispers', 380)
    render('box-bottom', BOX, BOX, page(BOX, BOX, back, BOX_CSS))


# ---- rules ---------------------------------------------------------------

LETTER = (2550, 3300)    # TGC Document: 8.5 x 11", no bleed

def build_rules():
    """rules.html, printed by Chrome to Letter, one PNG per page.

    The manual's own print stylesheet does the layout; only the paper size
    and the margins are overridden, because it is written for A4.
    """
    print('rules (Document, 2550x3300 per page)')
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob('rules-p*.png'):
        old.unlink()
    html = (ROOT / 'rules.html').read_text()
    # h2 carries its section number as a block inside it, and Chrome will break
    # between the two, stranding "THREE" at the foot of a page.
    override = ('<style>@media print { @page { size: 8.5in 11in; margin: 0.6in 0.6in 0.7in; }'
                ' h2 { break-inside: avoid; } }</style>\n</head>')
    html = html.replace('</head>', override, 1)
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
                        str(LETTER[0]), str(LETTER[1])], check=True)
    else:
        subprocess.run(['pdftoppm', '-png', '-scale-to-x', str(LETTER[0]), '-scale-to-y',
                        str(LETTER[1]), str(pdf), str(OUT / 'rules-p')], check=True)
    pages = sorted(OUT.glob('rules-p*.png'))
    for p in pages:
        assert Image.open(p).size == LETTER, p
        print(f'  {p.relative_to(ROOT)}')
    print(f'  {len(pages)} pages = {(len(pages) + 1) // 2} double-sided Documents')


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


STEPS = {'cards': build_cards, 'board': build_board, 'tiles': build_tiles, 'box': build_box,
         'rules': build_rules, 'shop': build_shop}

if __name__ == '__main__':
    wanted = sys.argv[1:] or list(STEPS)
    for step in wanted:
        STEPS[step]()
