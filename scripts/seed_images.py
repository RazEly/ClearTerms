"""Synthetic images for the seed corpus, drawn with Pillow.

No downloads and no bundled binaries: every image is generated, so the seeder
has nothing to fetch and nothing to license. Each kind is rendered once per run
and uploaded once; the driver hands the same attachment id to whichever post,
comment or message claims that kind.

Output is PNG (in ``settings.allowed_image_mimes``); the backend re-encodes to
WebP and derives a thumbnail on upload.
"""

import io
from collections.abc import Callable

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Palette — mirrors the app's dark surfaces so screenshots don't clash
# ---------------------------------------------------------------------------

BG = (18, 20, 26)
CARD = (28, 31, 40)
CARD_EDGE = (52, 57, 71)
TEXT = (233, 236, 243)
MUTED = (146, 154, 172)
ACCENT = (94, 149, 255)
DANGER = (232, 93, 88)
WARN = (226, 168, 62)
OK = (74, 189, 126)

WIDTH = 1280
HEIGHT = 800

_FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Best available scalable font, falling back to Pillow's built-in.

    The built-in is a bitmap face; ``load_default(size=...)`` scales it, so the
    layout still holds on a host with no system fonts installed.
    """
    candidates = _FONT_CANDIDATES if bold else _FONT_CANDIDATES[1:]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _wrap(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    """Greedy word wrap measured against the actual font."""
    lines: list[str] = []
    words = text.split()
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=font) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    return img, ImageDraw.Draw(img)


def _pill(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    label: str,
    color: tuple[int, int, int],
    size: int = 20,
) -> int:
    """Rounded label chip. Returns its right edge so callers can lay out a row."""
    font = _font(size, bold=True)
    pad_x, pad_y = 14, 8
    w = int(draw.textlength(label, font=font))
    x, y = xy
    box = (x, y, x + w + 2 * pad_x, y + size + 2 * pad_y)
    draw.rounded_rectangle(box, radius=(size + 2 * pad_y) // 2, fill=color)
    draw.text((x + pad_x, y + pad_y - 1), label, font=font, fill=BG)
    return box[2]


def _card(
    draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], radius: int = 18
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=CARD, outline=CARD_EDGE, width=2)


def _header(draw: ImageDraw.ImageDraw, title: str, subtitle: str) -> None:
    draw.text((64, 56), "ClearTerms", font=_font(26, bold=True), fill=ACCENT)
    draw.text((64, 104), title, font=_font(44, bold=True), fill=TEXT)
    draw.text((64, 164), subtitle, font=_font(22), fill=MUTED)


# ---------------------------------------------------------------------------
# The kinds
# ---------------------------------------------------------------------------

CATEGORIES = [
    ("Data Collection", 2),
    ("Arbitration", 2),
    ("Content Licensing", 2),
    ("Unilateral Changes", 1),
    ("Liability", 1),
    ("Exit Terms", 0),
]

SCORE_STYLE = {
    0: ("Absent", MUTED),
    1: ("Standard", OK),
    2: ("Aggressive", DANGER),
}


def clause_card() -> Image.Image:
    """A single flagged clause with its verbatim evidence."""
    img, draw = _canvas()
    _header(draw, "Content Licensing", "Flagged clause · verbatim evidence")

    _card(draw, (64, 236, WIDTH - 64, 560))
    _pill(draw, (96, 268), "AGGRESSIVE", DANGER)

    quote = (
        "“You grant us a worldwide, perpetual, irrevocable, royalty-free "
        "licence to use, reproduce, modify, publish and create derivative works "
        "from any content you upload, and to publicly display such content in "
        "connection with the Services and the promotion thereof.”"
    )
    font = _font(28)
    y = 336
    for line in _wrap(draw, quote, font, WIDTH - 256):
        draw.text((96, y), line, font=font, fill=TEXT)
        y += 42

    draw.line((96, 600, WIDTH - 96, 600), fill=CARD_EDGE, width=2)
    draw.text(
        (96, 632),
        "Why this matters",
        font=_font(22, bold=True),
        fill=MUTED,
    )
    explain = (
        "The licence has no time limit and is not scoped to operating the "
        "service. “Promotion” permits marketing use of your content "
        "without asking again."
    )
    y = 672
    for line in _wrap(draw, explain, _font(24), WIDTH - 200):
        draw.text((96, y), line, font=_font(24), fill=TEXT)
        y += 36
    return img


def score_chart() -> Image.Image:
    """Horizontal bars: how often each category came back aggressive."""
    img, draw = _canvas()
    _header(draw, "Aggressive findings by category", "40 popular sites, scored once each")

    counts = [
        ("Data Collection", 27),
        ("Arbitration", 24),
        ("Exit Terms", 13),
        ("Unilateral Changes", 11),
        ("Content Licensing", 9),
        ("Liability", 8),
    ]
    top = 250
    row_h = 78
    label_w = 320
    bar_x = 64 + label_w
    bar_max = WIDTH - bar_x - 140
    peak = max(c for _, c in counts)

    for i, (name, count) in enumerate(counts):
        y = top + i * row_h
        draw.text((64, y + 12), name, font=_font(26, bold=True), fill=TEXT)
        width = int(bar_max * count / peak)
        draw.rounded_rectangle(
            (bar_x, y, bar_x + bar_max, y + 44), radius=10, fill=CARD
        )
        color = DANGER if count > 20 else WARN if count > 10 else ACCENT
        draw.rounded_rectangle((bar_x, y, bar_x + width, y + 44), radius=10, fill=color)
        draw.text(
            (bar_x + width + 20, y + 8), str(count), font=_font(28, bold=True), fill=TEXT
        )
    draw.text(
        (64, top + len(counts) * row_h + 20),
        "Counted once per document; a document may be aggressive in several categories.",
        font=_font(20),
        fill=MUTED,
    )
    return img


def preferences_panel() -> Image.Image:
    """The preference checklist, two categories unchecked."""
    img, draw = _canvas()
    _header(draw, "Your checklist", "Verdicts are filtered by what you care about")

    enabled = [True, True, False, True, True, False]
    top = 244
    row_h = 80
    for i, ((name, _), on) in enumerate(zip(CATEGORIES, enabled, strict=True)):
        y = top + i * row_h
        _card(draw, (64, y, WIDTH - 64, y + 62), radius=12)
        box = (96, y + 15, 96 + 32, y + 47)
        if on:
            draw.rounded_rectangle(box, radius=8, fill=ACCENT)
            draw.line((104, y + 31, 111, y + 39), fill=BG, width=4)
            draw.line((111, y + 39, 126, y + 22), fill=BG, width=4)
        else:
            draw.rounded_rectangle(box, radius=8, outline=CARD_EDGE, width=3)
        draw.text(
            (152, y + 16),
            name,
            font=_font(28, bold=True),
            fill=TEXT if on else MUTED,
        )
        if not on:
            # MUTED, not CARD_EDGE: _pill writes its label in the background
            # colour, so the chip's fill has to be light enough to read against.
            _pill(draw, (WIDTH - 250, y + 12), "HIDDEN", MUTED, size=18)

    draw.text(
        (64, top + len(CATEGORIES) * row_h + 16),
        "Unchecking a category never re-runs the model — re-check it and past "
        "analyses show it again.",
        font=_font(20),
        fill=MUTED,
    )
    return img


def report_screenshot() -> Image.Image:
    """A per-clause breakdown, styled like the analysis report page."""
    img, draw = _canvas()

    # Browser chrome, so it reads as a screenshot rather than a poster.
    draw.rectangle((0, 0, WIDTH, 56), fill=CARD)
    for i, color in enumerate((DANGER, WARN, OK)):
        draw.ellipse((28 + i * 26, 20, 44 + i * 26, 36), fill=color)
    draw.rounded_rectangle((130, 14, WIDTH - 40, 42), radius=14, fill=BG)
    draw.text((150, 19), "clearterms.app/analyses/1482", font=_font(18), fill=MUTED)

    draw.text((64, 96), "Smart TV — Terms of Service", font=_font(40, bold=True), fill=TEXT)
    right = _pill(draw, (64, 158), "VERDICT: AVOID", DANGER, size=22)
    _pill(draw, (right + 16, 158), "5 OF 6 AGGRESSIVE", MUTED, size=22)

    top = 236
    row_h = 86
    for i, (name, _) in enumerate(CATEGORIES):
        y = top + i * row_h
        _card(draw, (64, y, WIDTH - 64, y + 68), radius=14)
        draw.text((100, y + 18), name, font=_font(28, bold=True), fill=TEXT)
        label, color = SCORE_STYLE[2 if i < 5 else 1]
        _pill(draw, (WIDTH - 300, y + 16), label.upper(), color, size=20)
    return img


def verdict_card() -> Image.Image:
    """The good-news verdict: every category standard."""
    img, draw = _canvas()
    _header(draw, "Nothing unusual", "All six categories scored standard")

    _card(draw, (64, 240, WIDTH - 64, 640))

    # A check mark, drawn rather than an emoji glyph no font is guaranteed to have.
    cx, cy = 240, 440
    draw.ellipse((cx - 110, cy - 110, cx + 110, cy + 110), outline=OK, width=10)
    draw.line((cx - 52, cy + 6, cx - 12, cy + 48), fill=OK, width=14)
    draw.line((cx - 12, cy + 48, cx + 56, cy - 46), fill=OK, width=14)

    draw.text((420, 320), "STANDARD", font=_font(56, bold=True), fill=OK)
    body = (
        "Arbitration clause removed in this revision. Data collection is scoped "
        "to operating the account, and the terms cannot change without 30 days' "
        "notice."
    )
    y = 400
    for line in _wrap(draw, body, _font(26), WIDTH - 560):
        draw.text((420, y), line, font=_font(26), fill=TEXT)
        y += 40

    _pill(draw, (420, y + 24), "6 / 6 STANDARD", OK, size=22)
    return img


KINDS: dict[str, Callable[[], Image.Image]] = {
    "clause_card": clause_card,
    "score_chart": score_chart,
    "preferences_panel": preferences_panel,
    "report_screenshot": report_screenshot,
    "verdict_card": verdict_card,
}


def render_png(kind: str) -> bytes:
    """Draw one kind and encode it as PNG bytes."""
    buf = io.BytesIO()
    KINDS[kind]().save(buf, format="PNG", optimize=True)
    return buf.getvalue()


if __name__ == "__main__":
    # Preview the whole set without touching the API: writes ./seed-preview/.
    from pathlib import Path

    out = Path("seed-preview")
    out.mkdir(exist_ok=True)
    for name in KINDS:
        (out / f"{name}.png").write_bytes(render_png(name))
        print(f"wrote {out / f'{name}.png'}")
