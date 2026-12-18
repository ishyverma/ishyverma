"""Draws the profile cards in assets/ (light) and assets/dark/. Run by
.github/workflows/redraw.yml.

They follow the portfolio as it is now: a sky of clouds and falling type, a
meadow set in type, the name boxed by hand, glass pills. The art is the site's
own, captured from it (src/art). Text is drawn as outlines and the art is
inlined, because GitHub shows SVGs as images, which cannot load fonts or files.
Needs GITHUB_TOKEN and uharfbuzz.
"""

import base64
import calendar
import json
import math
import os
import urllib.request
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import uharfbuzz as hb

HERE = Path(__file__).parent
OUT = HERE.parent / "assets"
LOGIN = "ishyverma"
WEEKS = 26
# Between cards. It is drawn into the images, see-through, because a README
# cannot set margins: they sit edge to edge, and each row fills the width.
GAP = 16


def oklch(l, c, h):
    """The portfolio's tokens (globals.css) are in OKLCH; SVG wants sRGB."""
    a, b = c * math.cos(math.radians(h)), c * math.sin(math.radians(h))
    L = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3
    M = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3
    S = (l - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = (
        4.0767416621 * L - 3.3077115913 * M + 0.2309699292 * S,
        -1.2684380046 * L + 2.6097574011 * M - 0.3413193965 * S,
        -0.0041960863 * L - 0.7034186147 * M + 1.7076147010 * S,
    )
    out = ""
    for v in rgb:
        v = min(1, max(0, v))
        v = 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
        out += f"{round(v * 255):02x}"
    return "#" + out


@dataclass
class Theme:
    name: str
    mat: str
    ink: str  # --foreground
    primary: str
    on_primary: str  # --primary-foreground
    secondary: str
    solid: str  # the one tile that stands out, like the site's dark pills
    on_solid: str
    glass: str  # --glass-color
    glass_opacity: float
    rim_opacity: float
    empty: str  # --contribution-0, as white over the mat
    empty_opacity: float
    levels: list
    veil: float  # how much mat to lay over the sky, so text stays easy to read
    green: str = "#16a34a"


LIGHT = Theme(
    name="light",
    mat=oklch(0.77, 0.105, 255),
    ink=oklch(0.17, 0.065, 264),
    primary=oklch(0.36, 0.19, 264),
    on_primary="#ffffff",
    secondary=oklch(0.91, 0.05, 250),
    solid=oklch(0.17, 0.065, 264),
    on_solid="#ffffff",
    glass="#ffffff",
    glass_opacity=0.42,
    rim_opacity=0.8,
    empty="#ffffff",
    empty_opacity=0.32,
    levels=[None, oklch(0.66, 0.15, 257), oklch(0.56, 0.19, 259), oklch(0.45, 0.2, 262), oklch(0.31, 0.15, 264)],
    veil=0.18,
)

DARK = Theme(
    name="dark",
    mat=oklch(0.22, 0.07, 262),
    ink="#ffffff",
    primary=oklch(0.85, 0.09, 250),
    on_primary=oklch(0.2, 0.07, 263),
    secondary=oklch(0.91, 0.05, 250),
    solid=oklch(0.85, 0.09, 250),
    on_solid=oklch(0.2, 0.07, 263),
    glass=oklch(0.15, 0.06, 263),
    glass_opacity=0.6,
    rim_opacity=0.2,
    empty="#ffffff",
    empty_opacity=0.1,
    levels=[None, oklch(0.4, 0.13, 260), oklch(0.54, 0.17, 258), oklch(0.7, 0.145, 254), oklch(0.89, 0.065, 248)],
    veil=0.25,
)

T = LIGHT  # The theme being drawn.

# The hand-drawn box around the name, in percent (the hero's own path).
BOX = "M{} {}Q{} {} {} {}Q{} {} {} {}Q{} {} {} {}Q{} {} {} {}"
BOX_POINTS = [(0, 1.5), (30, -1), (100, 0), (100.8, 45), (100, 100), (55, 98.5), (0, 100), (-0.6, 50), (0, 0.5)]


class Face:
    def __init__(self, key, file, cap, **axes):
        face = hb.Face(hb.Blob.from_file_path(str(HERE / "fonts" / file)))
        self.key, self.font, self.upem, self.cap = key, hb.Font(face), face.upem, cap
        if axes:
            self.font.set_variations(axes)

    def shape(self, s):
        buf = hb.Buffer()
        buf.add_str(s)
        buf.guess_segment_properties()
        hb.shape(self.font, buf)
        return [(i.codepoint, p.x_advance, p.x_offset) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

    def outline(self, gid):
        out = []
        n = lambda *v: " ".join(f"{x:.0f}" for x in v)
        f = hb.DrawFuncs()
        f.set_move_to_func(lambda x, y, d: out.append("M" + n(x, y)))
        f.set_line_to_func(lambda x, y, d: out.append("L" + n(x, y)))
        f.set_quadratic_to_func(lambda *a: out.append("Q" + n(*a[:4])))
        f.set_cubic_to_func(lambda *a: out.append("C" + n(*a[:6])))
        f.set_close_path_func(lambda d: out.append("Z"))
        self.font.draw_glyph(gid, f, None)
        return "".join(out)


HEAD = Face("h", "Bricolage.ttf", 660, wght=700, opsz=48, wdth=100)
BODY = Face("b", "InstrumentSans.ttf", 720, wght=450)
BODYM = Face("s", "InstrumentSans.ttf", 720, wght=550)
MONO = Face("m", "PaperMono.ttf", 710, wght=500)
MONOB = Face("n", "PaperMono.ttf", 710, wght=650)
PIXEL = Face("p", "GeistPixel.ttf", 722)
HAND = Face("c", "Caveat.ttf", 610)


def width(s, face, size, track=0):
    k = size / face.upem
    return sum(a * k + track for _, a, _ in face.shape(s)) - track


def wrap(s, face, size, room):
    lines = [""]
    for word in s.split():
        longer = f"{lines[-1]} {word}".strip()
        if width(longer, face, size) > room:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


class Card:
    def __init__(self, w, h, title):
        self.w, self.h, self.title = w, h, title
        self.defs, self.body = {}, []

    def add(self, s):
        self.body.append(s)

    def rect(self, x, y, w, h, fill, r=0, extra=""):
        self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{r:g}" fill="{fill}" {extra}/>')

    def text(self, x, y, s, face, size, fill=None, anchor="start", track=0, extra=""):
        """Returns the x where it ends."""
        fill = fill or T.ink
        w, k = width(s, face, size, track), size / face.upem
        x -= {"start": 0, "middle": w / 2, "end": w}[anchor]
        uses, pen = [], 0
        for gid, advance, dx in face.shape(s):
            key = f"{face.key}{gid}"
            if key not in self.defs:
                self.defs[key] = face.outline(gid)
            if self.defs[key]:
                uses.append(f'<use href="#{key}" x="{pen + dx:.0f}"/>')
            pen += advance + track / k
        self.add(f'<g transform="translate({x:.2f} {y:.2f}) scale({k:.5f} {-k:.5f})" fill="{fill}" {extra}>{"".join(uses)}</g>')
        return x + w

    def label(self, x, y, s, size=13, fill=None, anchor="start"):
        """The site's small print: mono, upper case, set wide."""
        return self.text(x, y, s.upper(), MONOB, size, fill, anchor, track=size * 0.1)

    def sky(self, x=0, y=0):
        """The site's sky: clouds and falling type. `x` and `y` pick which part."""
        w, h = self.w, self.h
        self.rect(0, 0, w, h, T.mat)
        self.add(image(f"sky-{T.name}.webp", -x, -y, 1000, 465))
        self.rect(0, 0, w, h, T.mat, extra=f'opacity="{T.veil}"')

    def glass(self, x, y, w, h, r=14):
        """A pane of the site's glass: tinted, with a bright rim."""
        self.rect(x, y, w, h, T.glass, r, f'fill-opacity="{T.glass_opacity}"')
        self.add(
            f'<rect x="{x + .75:g}" y="{y + .75:g}" width="{w - 1.5:g}" height="{h - 1.5:g}" rx="{r - .75:g}" '
            f'fill="none" stroke="#fff" stroke-opacity="{T.rim_opacity}" stroke-width="1.5"/>'
        )

    def solid(self, x, y, w, h, r=14):
        self.rect(x, y, w, h, T.solid, r)

    def save(self, name, r=22, left=0, right=0, bottom=GAP):
        """`left`, `right` and `bottom` are the gap around the card."""
        defs = "".join(f'<path id="{k}" d="{d}"/>' for k, d in self.defs.items() if d)
        w, h = self.w + left + right, self.h + bottom
        folder = OUT if T is LIGHT else OUT / "dark"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}" height="{h:g}" viewBox="{-left:g} 0 {w:g} {h:g}" role="img">'
            f'<title>{self.title.replace("&", "&amp;")}</title>'
            f'<defs><clipPath id="clip"><rect width="{self.w:g}" height="{self.h:g}" rx="{r}"/></clipPath>{defs}</defs>'
            f'<g clip-path="url(#clip)">{"".join(self.body)}</g></svg>\n'
        )

    def save_half(self, name, side, bottom=GAP):
        self.save(name, left=GAP / 2 * side, right=GAP / 2 * (1 - side), bottom=bottom)


_art = {}


def image(file, x, y, w, h, extra=""):
    if file not in _art:
        _art[file] = base64.b64encode((HERE / "art" / file).read_bytes()).decode()
    return f'<image href="data:image/webp;base64,{_art[file]}" x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" preserveAspectRatio="none" {extra}/>'


def arrow(card, x, y, size, color):
    """The up-right arrow in the portfolio's contact button."""
    card.add(f'<path transform="translate({x:g} {y:g}) scale({size / 24:g})" d="M7 7h10v10M7 17 17 7" fill="none" stroke="{color}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>')


def action(card, x, y, label, h=38):
    """The contact button: a primary pill, its arrow in a lighter well."""
    w = width(label.upper(), MONOB, 13, 1.3) + h + 24
    card.rect(x, y, w, h, T.primary, h / 2)
    card.add(f'<rect x="{x + .75:g}" y="{y + .75:g}" width="{w - 1.5:g}" height="{h - 1.5:g}" rx="{h / 2 - .75:g}" fill="none" stroke="#fff" stroke-opacity="0.3" stroke-width="1.5"/>')
    card.add(f'<circle cx="{x + h / 2:g}" cy="{y + h / 2:g}" r="{h / 2 - 5:g}" fill="{T.on_primary}" fill-opacity="0.18"/>')
    arrow(card, x + h / 2 - 8, y + h / 2 - 8, 16, T.on_primary)
    card.label(x + h + 6, y + h / 2 + 4.6, label, 13, T.on_primary)
    return w


def ring(card, x, y, size):
    card.add(
        f'<g transform="translate({x:g} {y:g}) scale({size / 32:g})"><circle cx="16" cy="16" r="15" fill="{T.ink}"/>'
        f'<circle cx="16" cy="16" r="7" stroke-width="5" fill="none" stroke="{T.secondary}"/></g>'
    )


def flower(card, x, y, size):
    petals = "".join(f'<ellipse cx="16" cy="16" rx="3.6" ry="15.5" transform="rotate({a} 16 16)"/>' for a in (0, 45, 90, 135))
    card.add(f'<g transform="translate({x:g} {y:g}) scale({size / 32:g})" fill="{T.ink}">{petals}<circle cx="16" cy="16" r="3.5" fill="{T.secondary}"/></g>')


def hero():
    c = Card(1000, 600, "Hi, I'm Shyam")
    # The meadow, scaled to the card's height and centred.
    aw = 1496 * c.h / 696
    c.rect(0, 0, c.w, c.h, T.mat)
    c.add(image(f"hero-{T.name}.webp", (c.w - aw) / 2, 0, aw, c.h))
    mid = c.w / 2

    # "Hi, I'm", by hand, with its pencil underline.
    c.text(mid, 62, "hi, I'm", HAND, 34, anchor="middle")
    c.add(f'<path transform="translate({mid - 40:g} 68)" d="M2 4Q40 0 78 3M10 8Q42 4 70 8" fill="none" stroke="{T.ink}" stroke-width="1.6" stroke-linecap="round"/>')

    # The name, boxed by hand.
    size = 76
    name = width("SHYAM", PIXEL, size)
    bw, bh = name + 64, 108
    bx, by = mid - bw / 2, 84
    d = BOX.format(*(round(v, 2) for px, py in BOX_POINTS for v in (bx + px * bw / 100, by + py * bh / 100)))
    c.add(f'<path d="{d}" fill="none" stroke="{T.ink}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>')
    stroke = 3 * PIXEL.upem / size
    c.text(mid, by + bh / 2 + size * PIXEL.cap / 2000, "SHYAM", PIXEL, size, anchor="middle",
           extra=f'stroke="{T.ink}" stroke-width="{stroke:.0f}" stroke-linejoin="round"')

    # Under it, the small print.
    s = "Backend & AI engineer"
    w = width(s.upper(), MONOB, 13, 1.3) + 16
    c.add(f'<circle cx="{mid - w / 2 + 5:g}" cy="219.5" r="5" fill="{T.ink}"/>')
    c.label(mid - w / 2 + 16, 224, s)

    # The promise, as large as the site sets it.
    x = c.text(mid - 22, 280, "I build systems that", HEAD, 44, anchor="middle", track=-1)
    ring(c, x + 10, 246, 36)
    x = c.text(mid - 22, 330, "don't lose work.", HEAD, 44, anchor="middle", track=-1)
    flower(c, x + 10, 296, 38)

    # Glass pills, like the bar along the bottom of the site.
    pills = ("open to backend & AI roles", "building Spool", "Delhi, India")
    widths = [width(p, BODYM, 14.5) + (46 if i == 0 else 30) for i, p in enumerate(pills)]
    x = mid - (sum(widths) + 8 * (len(pills) - 1)) / 2
    for i, (p, w) in enumerate(zip(pills, widths)):
        c.glass(x, 354, w, 36, 18)
        if i == 0:
            c.add(f'<circle cx="{x + 20:g}" cy="372" r="4.5" fill="{T.green}"/>')
        c.text(x + (32 if i == 0 else 15), 377, p, BODYM, 14.5)
        x += w + 8

    w = width("shyamverma.vercel.app".upper(), MONOB, 13, 1.3) + 38 + 24
    action(c, mid - w / 2, 408, "shyamverma.vercel.app")
    c.save("hero.svg")


def button(name, slot, label, note="", primary=False, last=False):
    """`slot` is its share of the row, gap included. A pill, like the site's."""
    gap = 0 if last else GAP
    c = Card(slot - gap, 50, label)
    if primary:
        c.rect(0, 0, c.w, 50, T.primary)
        fg, well = T.on_primary, T.on_primary
    else:
        c.sky(40 + slot, 120)
        c.glass(0, 0, c.w, 50, 25)
        fg, well = T.ink, T.ink
    c.add(f'<circle cx="25" cy="25" r="19" fill="{well}" fill-opacity="{0.18 if primary else 0.1}"/>')
    arrow(c, 15, 15, 20, fg)
    x = c.label(56, 30.5, label, 14.5, fg)
    if note:
        c.text(x + 10, 30.5, note, BODY, 14.5, fg)
    c.save(name, 25, right=gap)


def stats(days, today):
    c = Card(1000, 272, "On GitHub")
    c.sky(0, 40)
    c.text(42, 62, "On GitHub", HEAD, 32, track=-0.5)
    c.label(958, 59, f"as of {day(today)}", 12, anchor="end")

    months = Counter()
    for d, n, _ in days:
        months[d.year, d.month] += n
    (y, m), best = max(months.items(), key=lambda i: i[1])
    record = max(days, key=lambda i: i[1])
    tiles = (
        (sum(n for _, n, _ in days), "contributions in", "the last year"),
        (best, "my most productive month,", f"{calendar.month_name[m]} {y}"),
        (record[1], "my record for a single day,", day(record[0])),
    )
    w = (916 - 2 * GAP) / 3
    for i, (n, a, b) in enumerate(tiles):
        x, fg = 42 + i * (w + GAP), T.on_solid if i == 0 else T.ink
        if i == 0:
            c.solid(x, 88, w, 144, 18)
        else:
            c.glass(x, 88, w, 144, 18)
        c.text(x + 20, 150, f"{n:,}", HEAD, 58, fg, track=-1.5)
        c.text(x + 20, 188, a, BODY, 15.5, fg)
        c.text(x + 20, 210, b, BODY, 15.5, fg)
    c.save("stats.svg")


def head_action(c, label):
    """The small primary pill in a card's corner."""
    w = width(label.upper(), MONOB, 12.5, 1.25) + 52
    x = 450 - w
    c.rect(x, 30, w, 38, T.primary, 19)
    c.label(x + 16, 53.5, label, 12.5, T.on_primary)
    arrow(c, 450 - 33, 39, 20, T.on_primary)


def half(name, label, number, unit, action_label, parts, caption, shift, side):
    """`parts` are the (size, color) segments of the bar."""
    c = Card(492, 206, label)
    c.sky(side * 500 + 4, shift)
    c.label(42, 54, label, 13.5)
    head_action(c, action_label)
    x = c.text(41, 118, number, HEAD, 58, track=-1.5)
    c.text(x + 14, 117, unit, BODYM, 18)
    total, x = sum(n for n, _ in parts) or 1, 42
    for i, (n, color) in enumerate(parts):
        w = (408 - 3 * (len(parts) - 1)) * n / total
        c.rect(x, 138, w, 10, color, 5)
        x += w + 3
    c.text(42, 178, caption, BODY, 15)
    c.save_half(name, side)


INTERNSHIPS = [
    ("Swift Compute", "Backend Development Intern", "San Francisco, remote", "May - Jun 2026",
     "Built the APIs that provision and monitor GPU instances. Shipped the MVP in 5 weeks, and it powered the first client demo."),
    ("Get Interview Confidence", "Team Lead, Web Development Intern", "Remote", "Apr - May 2025",
     "Led 6 interns through a full rebuild, from Webflow to Next.js. Owned reviews and deploys, and reached Lighthouse 90+."),
]

PROJECTS = [
    ("ai-coding-agent", "AI Coding Agent", "Python · LangGraph · Docker",
     "Plans, writes, tests and fixes its own work. ~74% of its code accepted in benchmarks."),
    ("exchange", "Centralized Exchange", "Rust · PostgreSQL · Kafka",
     "A crypto exchange backend: a price-time priority matching engine behind a Binance-style API."),
    ("scaffold", "Scaffold", "TypeScript · Hono · BullMQ · Redis",
     "A GitHub App that reviews pull requests, with inline comments on security, performance and quality."),
    ("vault-sync", "VaultSync", "Go · SQLite · on Homebrew",
     "Notes in Vim that sync to Obsidian and Notion on save. One binary, with full-text search."),
]


def internships():
    c = Card(1000, 336, "Internships")
    c.sky(0, 100)
    c.text(42, 62, "Internships", HEAD, 32, track=-0.5)
    for i, (company, role, place, dates, text) in enumerate(INTERNSHIPS):
        x, fg = 42 + i * 466, T.on_solid if i == 0 else T.ink
        if i == 0:
            c.solid(x, 88, 450, 208, 18)
        else:
            c.glass(x, 88, 450, 208, 18)
        c.text(x + 24, 129, company, HEAD, 28, fg, track=-0.4)
        c.text(x + 24, 158, role, BODYM, 15.5, fg)
        c.label(x + 24, 180, f"{place} · {dates}", 11.5, fg)
        for j, line in enumerate(wrap(text, BODY, 17, 402)):
            c.text(x + 24, 219 + j * 25, line, BODY, 17, fg)
    c.save("internships.svg")


def project(slug, name, stack, text, shift, side, bottom):
    c = Card(492, 202, name)
    c.sky(side * 500 + 4, shift)
    c.text(42, 60, name, HEAD, 28, track=-0.4)
    head_action(c, "code")
    for j, line in enumerate(wrap(text, BODY, 17, 408)):
        c.text(42, 100 + j * 25, line, BODY, 17)
    c.label(42, 172, stack, 12)
    c.save_half(f"project-{slug}.svg", side, bottom)


def heatmap(days):
    # Whole weeks, from Sunday.
    last = days[-1][0]
    start = last - timedelta(days=(last.weekday() + 1) % 7 + 7 * (WEEKS - 1))
    days = [d for d in days if d[0] >= start]
    total = sum(n for _, n, _ in days)

    c = Card(1000, 436, f"{total:,} contributions in the last 6 months")
    c.sky(0, 20)
    x = c.text(42, 66, f"{total:,}", HEAD, 34, T.primary, track=-0.6)
    c.text(x + 11, 66, "contributions in the last 6 months", HEAD, 21)

    pitch, size = 920 / WEEKS, 920 / WEEKS - 4
    seen, names = None, []
    for w in range(WEEKS):
        d = start + timedelta(weeks=w)
        if d.month != seen:
            seen = d.month
            names.append((w, calendar.month_abbr[d.month]))
    for i, (w, s) in enumerate(names):
        if i + 1 == len(names) or names[i + 1][0] - w >= 2:
            c.text(42 + w * pitch, 103, s, BODYM, 14)

    for d, n, level in days:
        i = (d - start).days
        x, y = 42 + i // 7 * pitch, 118 + i % 7 * pitch
        swatch(c, x, y, size, level)
        if n:
            light_cell = level <= (1 if T is LIGHT else 2)
            fg = T.ink if light_cell else ("#ffffff" if T is LIGHT else T.on_primary)
            c.text(x + size / 2, y + size / 2 + 4, str(n), MONOB, 12, fg, "middle")

    c.text(42, 402, "contributions per day", BODY, 14.5)
    x = c.text(958, 402, "more", BODY, 14.5, anchor="end") - width("more", BODY, 14.5) - 10 - 5 * 20 + 4
    for level in range(5):
        swatch(c, x + level * 20, 389, 16, level)
    c.text(x - 10, 402, "less", BODY, 14.5, anchor="end")
    c.save("heatmap.svg", bottom=0)


def swatch(c, x, y, size, level):
    r = 5 if size > 20 else 3
    if level:
        c.rect(round(x, 2), y, round(size, 2), round(size, 2), T.levels[level], r)
    else:
        c.rect(round(x, 2), y, round(size, 2), round(size, 2), T.empty, r, f'fill-opacity="{T.empty_opacity}"')


def day(d):
    return f"{d.day} {calendar.month_abbr[d.month]} {d.year}"


# Graphify cherry-picks pull requests, which GitHub shows as closed rather than
# merged, so there it is the commits that count.
QUERY = """query($login: String!, $prs: String!, $id: ID!) {
  user(login: $login) { contributionsCollection { contributionCalendar {
    weeks { contributionDays { date contributionCount contributionLevel } } } } }
  pangolin: search(type: ISSUE, query: $prs) { issueCount }
  graphify: repository(owner: "Graphify-Labs", name: "graphify") { defaultBranchRef { target {
    ... on Commit { history(author: {id: $id}) { totalCount } } } } }
}"""
RANK = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]


def fetch():
    user = query("query($login: String!) { user(login: $login) { id } }", login=LOGIN)["user"]
    data = query(QUERY, login=LOGIN, id=user["id"], prs=f"author:{LOGIN} is:pr is:merged repo:fosrl/pangolin")
    weeks = data["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = [
        (date.fromisoformat(d["date"]), d["contributionCount"], RANK.index(d["contributionLevel"]))
        for w in weeks
        for d in w["contributionDays"]
    ]
    print(f"{sum(n for _, n, _ in days)} contributions in the year, last day {days[-1][0]}: {days[-1][1]}")
    graphify = data["graphify"]["defaultBranchRef"]["target"]["history"]["totalCount"]
    return days, graphify, data["pangolin"]["issueCount"]


def query(text, **variables):
    body = {"query": text, "variables": variables}
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps(body).encode(),
        {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        raise SystemExit(result["errors"])
    return result["data"]


def draw(days, graphify, pangolin):
    hero()
    button("link-site.svg", 350, "shyamverma.vercel.app", primary=True)
    button("link-linkedin.svg", 220, "LinkedIn")
    button("link-spool.svg", 270, "Spool", "on GitHub")
    button("link-blog.svg", 160, "Blog", last=True)
    stats(days, datetime.now(timezone(timedelta(hours=5, minutes=30))).date())
    # From the portfolio: one engine, 484 to 9,907 steps/s.
    half("spool.svg", "Spool", "9,907", "steps/s", "read", [(484, T.solid), (9907 - 484, T.levels[2])],
         "one engine, up from 484. 0 lost steps", 120, side=0)
    half("open-source.svg", "Open source", f"{graphify + pangolin}", "merged PRs", "see",
         [(graphify, T.levels[2]), (pangolin, T.levels[1])], f"{graphify} Graphify · {pangolin} Pangolin", 200, side=1)
    internships()
    for i, args in enumerate(PROJECTS):
        project(*args, shift=(260, 40, 200, 120)[i], side=i % 2, bottom=GAP if i < 2 else 0)
    heatmap(days)


def main():
    global T
    data = fetch()
    for T in (LIGHT, DARK):
        draw(*data)


if __name__ == "__main__":
    main()
