"""Cover art for articles: one motif and palette per topic, varied by article."""
import math
import random

PALETTE = {  # background, main shape, accent
    "mcp-and-tools": ("#cfe6ee", "#1d5f78", "#a3195b"),
    "skills-and-instructions": ("#f8e4a6", "#7a4f0c", "#fffaf0"),
    "context-and-memory": ("#dbe2f8", "#33479c", "#e2a51b"),
    "multi-agent-teams": ("#f8d3df", "#98164f", "#1d5f78"),
    "harness-and-loops": ("#d2ebdc", "#1d6548", "#e07f2a"),
    "review-and-verification": ("#17303b", "#4f8ba1", "#f5c842"),
    "google-cloud-and-data": ("#c5daf4", "#1b4f94", "#ffffff"),
    "operating-model": ("#e8daf1", "#5f2c80", "#e58b3a"),
}


def ports(r, m, a):
    left, right = [40 + i * 45 for i in range(5)], [40 + i * 45 for i in range(5)]
    r.shuffle(right)
    hot = r.randrange(5)
    out = ""
    for i, (y1, y2) in enumerate(zip(left, right)):
        c, w = (a, 9) if i == hot else (m, 5)
        out += (f'<path class="mv" style="--i:{i}" pathLength="100" d="M70 {y1}C200 {y1} 200 {y2} 330 {y2}" fill="none" stroke="{c}" stroke-width="{w}"/>'
                f'<circle cx="70" cy="{y1}" r="12" fill="{c}"/><rect x="318" y="{y2 - 12}" width="24" height="24" fill="{c}"/>')
    return out


def sheets(r, m, a):
    out = ""
    for i in range(4):
        x, y, t = 95 + i * 38 + r.randint(-8, 8), 48 + r.randint(-14, 18), r.randint(-13, 13)
        lines = "".join(f'<path d="M{x + 18} {y + 32 + k * 23}h{r.randint(45, 88)}" stroke="{m}" stroke-width="7"/>' for k in range(5))
        out += f'<g class="mv" style="--i:{i}"><g transform="rotate({t} {x + 62} {y + 80})"><rect x="{x}" y="{y}" width="124" height="160" fill="{a}" stroke="{m}" stroke-width="5"/>{lines}</g></g>'
    return out


def strata(r, m, a):
    out, hot = "", r.randrange(1, 6)
    for i in range(7):
        y, p, h = 46 + i * 33, r.uniform(0, 6), r.randint(9, 20)
        pts = " ".join(f"{x},{y + h * math.sin(x / 62 + p):.0f}" for x in range(-52, 463, 14))
        out += f'<polyline class="mv" style="--i:{i}" points="{pts}" fill="none" stroke="{a if i == hot else m}" stroke-width="{16 if i == hot else 6}"/>'
    return out


def branches(r, m, a):
    out = f'<path d="M0 130H400" stroke="{m}" stroke-width="8"/>'
    for i, y in enumerate((40, 85, 175, 220)):
        s, e = r.randint(20, 90), r.randint(290, 360)
        c = a if i % 2 else m
        out += f'<path class="mv" style="--i:{i}" pathLength="100" d="M{s} 130C{s + 35} 130 {s + 15} {y} {s + 60} {y}H{e - 60}C{e - 15} {y} {e - 35} 130 {e} 130" fill="none" stroke="{c}" stroke-width="6"/>'
        out += "".join(f'<circle cx="{r.randint(s + 65, e - 65)}" cy="{y}" r="10" fill="{c}"/>' for _ in range(2))
    return out + f'<circle cx="372" cy="130" r="17" fill="{a}"/>'


def loops(r, m, a):
    cx, cy, out, hot = r.randint(150, 250), 130, "", r.randrange(5)
    for i in range(5):
        q = 20 + i * 23
        L = 2 * math.pi * q
        out += (f'<g class="mv" style="--i:{i}"><circle cx="{cx}" cy="{cy}" r="{q}" fill="none" stroke="{a if i == hot else m}" stroke-width="12" '
                f'stroke-dasharray="{L * r.uniform(.55, .85):.0f} {L:.0f}" transform="rotate({r.randrange(360)} {cx} {cy})"/></g>')
    return out


def checks(r, m, a):
    out, hot = "", (r.randrange(1, 6), r.randrange(1, 3))
    for i in range(7):
        for j in range(4):
            x, y = 31 + i * 50, 33 + j * 50
            if (i, j) == hot:
                out += f'<g class="mv hot"><rect x="{x - 8}" y="{y - 8}" width="54" height="54" fill="{a}"/><path d="M{x + 5} {y + 20}l10 11 19-24" fill="none" stroke="#17303b" stroke-width="7"/></g>'
            else:
                f = m if r.random() < .55 else "none"
                out += f'<rect class="mv" style="--i:{i}" x="{x}" y="{y}" width="38" height="38" fill="{f}" stroke="{m}" stroke-width="3"/>'
    return out


def blocks(r, m, a):
    out = ""
    for i in range(7):
        x, h = 34 + i * 48, r.randint(40, 170)
        out += (f'<g class="mv" style="--i:{i}"><path d="M{x} {230 - h}l22-13 22 13v{h}l-22 13-22-13z" fill="{m}"/><path d="M{x} {230 - h}l22 13 22-13-22-13z" fill="{a}"/>'
                f'<path d="M{x} {230 - h}l22 13v{h}l-22-13z" fill="{m}" stroke="{a}" stroke-width="1.5"/></g>')
    return out


def tree(r, m, a):
    out, dots = "", f'<circle cx="200" cy="44" r="20" fill="{a}"/>'
    for i, x in enumerate((80, 200, 320)):
        out += f'<path d="M200 44V90H{x}V132" fill="none" stroke="{m}" stroke-width="6"/>'
        dots += f'<rect x="{x - 17}" y="115" width="34" height="34" fill="{m}"/>'
        n = r.randint(2, 3)
        for k in range(n):
            kx = x + (k - (n - 1) / 2) * 38
            out += f'<path d="M{x} 132V178H{kx}V214" fill="none" stroke="{m}" stroke-width="5"/>'
            dots += f'<circle class="mv" style="--i:{i + k}" cx="{kx}" cy="216" r="11" fill="{a if r.random() < .35 else m}"/>'
    return out + dots


MOTIF = dict(zip(PALETTE, (ports, sheets, strata, branches, loops, checks, blocks, tree)))


def cover(topic, seed):
    bg, m, a = PALETTE[topic]
    return (f'<svg class="cover {MOTIF[topic].__name__}" viewBox="0 0 400 260" preserveAspectRatio="xMidYMid slice" aria-hidden="true">'
            f'<rect width="400" height="260" fill="{bg}"/>{MOTIF[topic](random.Random(seed), m, a)}</svg>')
