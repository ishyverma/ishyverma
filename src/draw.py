"""Draws the profile cards in assets/. Run by .github/workflows/redraw.yml.

Text is drawn as outlines and the art is inlined, because GitHub shows SVGs as
images, which cannot load fonts or files. Needs GITHUB_TOKEN and uharfbuzz.
"""

import base64
import calendar
import json
import os
import urllib.request
from collections import Counter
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

# The portfolio's own tokens (globals.css), as sRGB.
def oklch(l, c, h):
    import math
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

MAT = oklch(0.77, 0.105, 255)
INK = oklch(0.17, 0.065, 264)
PRIMARY = oklch(0.36, 0.19, 264)
SKY = oklch(0.91, 0.05, 250)
WHITE = "#ffffff"
LEVELS = [None, oklch(0.66, 0.15, 257), oklch(0.56, 0.19, 259), oklch(0.45, 0.2, 262), oklch(0.31, 0.15, 264)]

SV = "M0 0h64v64h-64ZM64 0h64v64h-64ZM128 0h64v64h-64ZM0 64h64v64h-64ZM0 128h64v64h-64ZM64 128h64v64h-64ZM128 128h64v64h-64ZM128 192h64v64h-64ZM0 256h64v64h-64ZM64 256h64v64h-64ZM128 256h64v64h-64ZM256 0h64v64h-64ZM384 0h64v64h-64ZM256 64h64v64h-64ZM384 64h64v64h-64ZM256 128h64v64h-64ZM384 128h64v64h-64ZM256 192h64v64h-64ZM384 192h64v64h-64ZM320 256h64v64h-64Z"
# The hand-drawn box around the name, in percent.
BOX = "M{} {}Q{} {} {} {}Q{} {} {} {}Q{} {} {} {}Q{} {} {} {}"
BOX_POINTS = [(0, 1.5), (30, -1), (100, 0), (100.8, 45), (100, 100), (55, 98.5), (0, 100), (-0.6, 50), (0, 0.5)]


class Face:
    def __init__(self, key, file, **axes):
        face = hb.Face(hb.Blob.from_file_path(str(HERE / "fonts" / file)))
        self.key, self.font, self.upem = key, hb.Font(face), face.upem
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


HEAD = Face("h", "Bricolage.ttf", wght=700, opsz=48, wdth=100)
BODY = Face("b", "Bricolage.ttf", wght=500, opsz=24, wdth=100)
MONO = Face("m", "PaperMono.ttf", wght=500)
MONOB = Face("n", "PaperMono.ttf", wght=700)
PIXEL = Face("p", "GeistPixel.ttf")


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
        self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{r}" fill="{fill}" {extra}/>')

    def text(self, x, y, s, face, size, fill=INK, anchor="start", track=0, extra=""):
        """Returns the x where it ends."""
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

    def paper(self, light=1.0, shift=0):
        """Graph paper in the sun. `shift` picks which part of the light."""
        w, h = self.w, self.h
        self.rect(0, 0, w, h, MAT)
        self.add(image("light.webp", 0, -shift, 1000, 900, f'opacity="{light}"'))
        for i, start in ((0, w / 2 % 48), (1, 24)):
            size = h if i else w
            p = start
            n = -round((w / 2 - start) / 48) if not i else 0
            while p < size:
                o = 0.22 if n % 2 == 0 else 0.11
                d = f"M0 {p:g}H{w}" if i else f"M{p:g} 0V{h}"
                self.add(f'<path d="{d}" stroke="#fff" stroke-opacity="{o}"/>')
                p, n = p + 48, n + 1

    def glass(self, x, y, w, h, r=14):
        self.rect(x, y, w, h, WHITE, r, 'fill-opacity="0.42"')
        self.add(f'<rect x="{x + .75:g}" y="{y + .75:g}" width="{w - 1.5:g}" height="{h - 1.5:g}" rx="{r - .75}" fill="none" stroke="#fff" stroke-opacity="0.75" stroke-width="1.5"/>')

    def save(self, name, r=22, left=0, right=0, bottom=GAP):
        """`left`, `right` and `bottom` are the gap around the card."""
        defs = "".join(f'<path id="{k}" d="{d}"/>' for k, d in self.defs.items() if d)
        w, h = self.w + left + right, self.h + bottom
        (OUT / name).write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}" height="{h:g}" viewBox="{-left:g} 0 {w:g} {h:g}" role="img">'
            f'<title>{self.title.replace("&", "&amp;")}</title>'
            f'<defs><clipPath id="clip"><rect width="{self.w:g}" height="{self.h:g}" rx="{r}"/></clipPath>{defs}</defs>'
            f'<g clip-path="url(#clip)">{"".join(self.body)}</g></svg>\n'
        )

    def save_half(self, name, side, bottom=GAP):
        self.save(name, left=GAP / 2 * side, right=GAP / 2 * (1 - side), bottom=bottom)


def image(file, x, y, w, h, extra=""):
    data = base64.b64encode((HERE / "art" / file).read_bytes()).decode()
    return f'<image href="data:image/webp;base64,{data}" x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="none" {extra}/>'


def arrow(card, x, y, size, color):
    """The up-right arrow in the portfolio's contact button."""
    card.add(f'<path transform="translate({x:g} {y:g}) scale({size / 24:g})" d="M7 7h10v10M7 17 17 7" fill="none" stroke="{color}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>')


def flower(card, x, y, size):
    petals = "".join(f'<ellipse cx="16" cy="16" rx="3.6" ry="15.5" transform="rotate({a} 16 16)"/>' for a in (0, 45, 90, 135))
    card.add(f'<g transform="translate({x:g} {y:g}) scale({size / 32:g})" fill="{INK}">{petals}<circle cx="16" cy="16" r="3.5" fill="{SKY}"/></g>')


def hero():
    c = Card(1000, 476, "Hi, I'm Shyam")
    c.paper(shift=40)
    c.add(f'<path transform="translate(60 88) scale(0.232)" d="{SV}" fill="{PRIMARY}"/>')

    x = c.text(202, 138, "Hi, I'm", HEAD, 68, track=-1.6) + 20
    name = width("SHYAM", PIXEL, 70)
    bx, by, bw, bh = x, 70, name + 46, 94
    d = BOX.format(*(round(v, 2) for px, py in BOX_POINTS for v in (bx + px * bw / 100, by + py * bh / 100)))
    c.add(f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')
    c.text(bx + 23, 142, "SHYAM", PIXEL, 70, extra=f'stroke="{INK}" stroke-width="{3.4 * PIXEL.upem / 70:.0f}"')

    x = c.text(202, 213, "Backend & AI engineer. I build systems that don't lose work.", BODY, 25)
    flower(c, x + 12, 193, 25)

    x = 202
    for i, s in enumerate(("open to backend & AI roles", "building Spool", "Delhi, India")):
        w = width(s, MONOB, 13.5) + (48 if i == 0 else 32)
        if i == 0:
            c.rect(x, 238, w, 36, INK, 18)
            c.add(f'<circle cx="{x + 20:g}" cy="256" r="4.5" fill="{MAT}"/>')
        else:
            c.glass(x, 238, w, 36, 18)
        c.text(x + (32 if i == 0 else 16), 260.5, s, MONOB, 13.5, WHITE if i == 0 else INK)
        x += w + 10

    # A sticker, stuck on at an angle.
    s = "shyamverma.vercel.app"
    w = width(s, MONOB, 14.5) + 34
    c.add(f'<g transform="rotate(-4 {960 - w / 2:g} 54)">')
    c.rect(960 - w, 32, w, 42, PRIMARY)
    c.text(960 - w / 2, 58, s, MONOB, 14.5, WHITE, "middle")
    c.add("</g>")

    c.add(image("plants.webp", 0, 274, 1000, 240))
    c.save("hero.svg")


def button(name, slot, label, note="", primary=False, last=False):
    """`slot` is its share of the row, gap included."""
    fg = WHITE if primary else INK
    gap = 0 if last else GAP
    c = Card(slot - gap, 50, label)
    c.rect(0, 0, c.w, 50, PRIMARY if primary else MAT)
    c.rect(6, 6, 38, 38, WHITE if primary else PRIMARY)
    arrow(c, 15, 15, 20, PRIMARY if primary else WHITE)
    x = c.text(59, 31, label, MONOB, 17, fg)
    if note:
        c.text(x + 12, 30.5, note, MONO, 14, fg)
    c.save(name, 0, right=gap)


def stats(days, today):
    c = Card(1000, 272, "On GitHub")
    c.paper(0.5, 330)
    c.text(42, 62, "On GitHub", HEAD, 32, track=-0.5)
    c.text(958, 60, f"redrawn every night · {day(today)}", MONO, 13.5, anchor="end")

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
        x, fg = 42 + i * (w + GAP), WHITE if i == 0 else INK
        if i == 0:
            c.rect(x, 88, w, 144, INK, 14)
        else:
            c.glass(x, 88, w, 144)
        c.text(x + 20, 150, f"{n:,}", HEAD, 58, fg, track=-1.5)
        c.text(x + 20, 188, a, MONO, 14.5, fg)
        c.text(x + 20, 209, b, MONO, 14.5, fg)
    c.save("stats.svg")


def half(name, label, number, unit, action, parts, caption, shift, side):
    """`parts` are the (size, color) segments of the bar."""
    c = Card(492, 206, label)
    c.paper(0.5, shift)
    c.text(42, 55, label.upper(), MONOB, 14, track=0.8)
    w = width(action, MONOB, 14) + 52
    c.rect(450 - w, 30, w, 38, PRIMARY)
    c.text(450 - w + 15, 54, action, MONOB, 14, WHITE)
    arrow(c, 450 - 33, 39, 20, WHITE)
    x = c.text(41, 118, number, HEAD, 58, track=-1.5)
    c.text(x + 14, 117, unit, MONO, 18)
    total, x = sum(n for n, _ in parts) or 1, 42
    for i, (n, color) in enumerate(parts):
        w = (408 - 3 * (len(parts) - 1)) * n / total
        c.rect(x, 138, w, 10, color)
        x += w + 3
    c.text(42, 178, caption, MONO, 14)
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
    c.paper(0.5, 60)
    c.text(42, 62, "Internships", HEAD, 32, track=-0.5)
    for i, (company, role, place, dates, text) in enumerate(INTERNSHIPS):
        x, fg = 42 + i * 466, WHITE if i == 0 else INK
        if i == 0:
            c.rect(x, 88, 450, 208, INK, 14)
        else:
            c.glass(x, 88, 450, 208)
        c.text(x + 24, 129, company, HEAD, 28, fg, track=-0.4)
        c.text(x + 24, 158, role, MONOB, 14.5, fg)
        c.text(x + 24, 180, f"{place} · {dates}", MONO, 14, fg)
        for j, line in enumerate(wrap(text, BODY, 17, 402)):
            c.text(x + 24, 219 + j * 25, line, BODY, 17, fg)
    c.save("internships.svg")


def project(slug, name, stack, text, shift, side, bottom):
    c = Card(492, 202, name)
    c.paper(0.5, shift)
    c.text(42, 60, name, HEAD, 28, track=-0.4)
    w = width("code", MONOB, 14) + 52
    c.rect(450 - w, 30, w, 38, PRIMARY)
    c.text(450 - w + 15, 54, "code", MONOB, 14, WHITE)
    arrow(c, 450 - 33, 39, 20, WHITE)
    for j, line in enumerate(wrap(text, BODY, 17, 408)):
        c.text(42, 100 + j * 25, line, BODY, 17)
    c.text(42, 172, stack, MONOB, 14)
    c.save_half(f"project-{slug}.svg", side, bottom)


def heatmap(days):
    # Whole weeks, from Sunday.
    last = days[-1][0]
    start = last - timedelta(days=(last.weekday() + 1) % 7 + 7 * (WEEKS - 1))
    days = [d for d in days if d[0] >= start]
    total = sum(n for _, n, _ in days)

    c = Card(1000, 436, f"{total:,} contributions in the last 6 months")
    c.paper(0.4, 420)
    x = c.text(42, 66, f"{total:,}", HEAD, 34, PRIMARY, track=-0.6)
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
            c.text(42 + w * pitch, 103, s, MONO, 14)

    for d, n, level in days:
        i = (d - start).days
        x, y = 42 + i // 7 * pitch, 118 + i % 7 * pitch
        swatch(c, x, y, size, level)
        if n:
            c.text(x + size / 2, y + size / 2 + 4, str(n), MONOB, 12, INK if level == 1 else WHITE, "middle")

    c.text(42, 402, "contributions per day", MONO, 14)
    x = c.text(958, 402, "more", MONO, 14, anchor="end") - width("more", MONO, 14) - 10 - 5 * 20 + 4
    for level in range(5):
        swatch(c, x + level * 20, 389, 16, level)
    c.text(x - 10, 402, "less", MONO, 14, anchor="end")
    c.save("heatmap.svg", bottom=0)


def swatch(c, x, y, size, level):
    r = 5 if size > 20 else 3
    if level:
        c.rect(round(x, 2), y, round(size, 2), round(size, 2), LEVELS[level], r)
    else:
        c.rect(round(x, 2), y, round(size, 2), round(size, 2), WHITE, r, 'fill-opacity="0.32"')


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


def main():
    days, graphify, pangolin = fetch()
    OUT.mkdir(exist_ok=True)
    hero()
    button("link-site.svg", 350, "shyamverma.vercel.app", primary=True)
    button("link-linkedin.svg", 220, "LinkedIn")
    button("link-spool.svg", 270, "Spool", "on GitHub")
    button("link-blog.svg", 160, "Blog", last=True)
    stats(days, datetime.now(timezone(timedelta(hours=5, minutes=30))).date())
    # From the portfolio: one engine, 484 to 9,907 steps/s.
    half("spool.svg", "Spool", "9,907", "steps/s", "read", [(484, INK), (9907 - 484, PRIMARY)], "one engine, up from 484. 0 lost steps", 120, side=0)
    half("open-source.svg", "Open source", f"{graphify + pangolin}", "merged PRs", "see",
         [(graphify, PRIMARY), (pangolin, LEVELS[2])], f"{graphify} Graphify · {pangolin} Pangolin", 560, side=1)
    internships()
    for i, args in enumerate(PROJECTS):
        project(*args, shift=(260, 620, 480, 20)[i], side=i % 2, bottom=GAP if i < 2 else 0)
    heatmap(days)


if __name__ == "__main__":
    main()
