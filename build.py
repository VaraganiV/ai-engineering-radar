#!/usr/bin/env python3
"""Build the AI Engineering Radar site from the Markdown files in content/.

    pip3 install -r requirements.txt
    python3 build.py            # writes the site to _site/
    python3 build.py --serve    # builds, then opens a preview at localhost:8000

content/digest/DDMMYY-Title.md       each story in the file becomes its own article
content/leadership/DDMMYY-Title.md   one article per file
content/guides/N-slug.md             evergreen guides, ordered by N
"""
import datetime as dt
import hashlib
import html
import json
import math
import re
import shutil
import sys
from pathlib import Path

from markdown_it import MarkdownIt

from covers import cover

# ---------------------------------------------------------------- settings
SITE_URL = "https://varaganiv.github.io/ai-engineering-radar/"
HIDE_INTERVIEW = True  # True removes interview challenges and talking points
HIDE_SUCCESS_CRITERIA = True  # leaves out the "you should be able to" checklist
RADAR_DAYS = 28
PER_PAGE = 15
TAGLINE = "Notes on building software with AI agents"

# Headings in the source files, and what readers see instead. "" removes the heading only.
HEADINGS = {
    "What's Happening?": "", "Understand the Magic": "How it works", "Why Should I Care?": "Why it matters",
    "My Engineering Takeaway": "Try this", "ELI15": "In plain terms", "Senior Principal View": "Going deeper",
    "Concept of the Day": "The idea", "Today's Essential AI Radar": "Also in the news",
    "Hands-on Assignment (≈20 min)": "Try it in 20 minutes", "Required Research & References": "Further reading",
    "Daily Engineering Discovery": "One thing to learn", "Verifiable Success Criteria": "Check your understanding",
}
LEADERSHIP_ORDER = ["The idea", "Try it in 20 minutes", "Also in the news", "Further reading"]

# name, slug, description, pattern. Each story and lesson gets the best match
# as its main topic, plus any other topic that matches strongly.
TOPICS = [
    ("MCP and tools", "mcp-and-tools", "How agents reach tools, data and events through MCP.",
     r"\bmcps?\b|tool calls?|tool definitions?|gateway|code mode|devtools|browser"),
    ("Skills and instructions", "skills-and-instructions", "CLAUDE.md, AGENTS.md, skills and other guidance agents read.",
     r"\bskills?\b|agents\.md|claude\.md|playbooks?|\brules?\b|intent\.md|plan\.md"),
    ("Context and memory", "context-and-memory", "Giving agents the right information and keeping it between sessions.",
     r"\bcontext\b|\btokens?\b|\bmemory\b|hand-?offs?|knowledge graph|code graph|codekb|grepping|\bkv\b|checkpoint files?|semantic"),
    ("Multi-agent teams", "multi-agent-teams", "Running several agents in parallel without collisions.",
     r"multi-?agents?|parallel|worktrees?|orchestrat\w+|subagents?|collisions?|collide|concurrent|fleet|agent teams?|multiplayer|concord"),
    ("Harness and loops", "harness-and-loops", "The hooks, loops and scaffolding around the model.",
     r"harness\w*|\bloops?\b|\bhooks?\b|event-driven|wake up|\bevents?\b|factory|workflow engine|layers"),
    ("Review and verification", "review-and-verification", "Evals, tests, code review and approval gates.",
     r"review\w*|verif\w+|\bevals?\b|evaluation|\btests?\b|\bprs?\b|approv\w+|\bgates?\b|shift.left|claude ship|chaos monkey|observab\w+|tracing"),
    ("Google Cloud and data", "google-cloud-and-data", "Agent runtimes, BigQuery and analytics on Google Cloud.",
     r"\bgcp\b|\bgke\b|google cloud|bigquery|gemini|substrate|compute engine|spanner\w*|data quality|analytics|pipelines?"),
    ("Operating model", "operating-model", "Governance, identity, measurement and how teams change.",
     r"governance|governed|\bidentity\b|operating model|charter|maturity|transformation|organi[sz]ation\w*|baseline|readiness|leadership|productivity|\bsdlc\b|\bpolicy\b"),
]
TOPIC = {t[1]: t for t in TOPICS}
SECTIONS = {
    "digest": ("Articles", "Everything published here, newest first."),
    "leadership": ("Leadership", "Longer reads on running engineering teams that work with AI agents."),
}

ROOT = Path(__file__).resolve().parent
CONTENT, OUT = ROOT / "content", ROOT / "_site"
BASE = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
VER = hashlib.md5(b"".join(p.read_bytes() for p in sorted((ROOT / "assets").glob("*.*")))).hexdigest()[:8]
esc = html.escape

# ---------------------------------------------------------------- markdown
md = MarkdownIt("commonmark", {"html": False}).enable("table")


def _fence(self, tokens, idx, options, env):
    tok = tokens[idx]
    lang = (tok.info or "").strip().split(" ")[0]
    if lang == "mermaid":
        env["mermaid"] = True
        return f'<figure class="diagram"><pre class="mermaid">{esc(tok.content)}</pre></figure>\n'
    return f'<div class="code"><pre tabindex="0"><code>{esc(tok.content)}</code></pre></div>\n'


def _table_open(self, tokens, idx, options, env):
    return '<div class="table" tabindex="0"><table>\n'


md.add_render_rule("fence", _fence)
md.add_render_rule("table_open", _table_open)
md.add_render_rule("table_close", lambda self, t, i, o, e: "</table></div>\n")


def autolink(text):
    """Wrap bare URLs in <> so they become links, leaving code and existing links alone."""
    parts = re.split(r"(```.*?```|`[^`\n]*`|\]\([^)]*\)|<https?://[^>]*>)", text, flags=re.S)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"https?://[^\s<>)\]]*[^\s<>)\].,;:!?*_'\"”’]", r"<\g<0>>", parts[i])
    return "".join(parts)


def to_html(text, env=None):
    return md.render(autolink(text), env if env is not None else {})


def inline(text):
    return md.renderInline(text)


def plain(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"[*_`#>|]", "", text)).strip()


def slugify(text, limit=70):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:limit].strip("-")


def shorten(text, n=170):
    if len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0].rstrip(",;:.–—- ") + "…"


# ---------------------------------------------------------------- reading files
NAME_RE = re.compile(r"^(\d{2})(\d{2})(\d{2})-(.+)\.md$")


def clean(raw):
    raw = re.sub(r"\s*<grok:render.*?</grok:render>", "", raw, flags=re.S)
    raw = re.sub(r"\n#{2,3}\s*Aggregation Instructions.*\Z", "\n", raw, flags=re.S)
    out, fenced = [], False
    for line in raw.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and re.fullmatch(r"\s*(-{3,}|\*{3,})\s*", line):
            line = ""
        out.append(line)
    return "\n".join(out)


def reword(text):
    def swap(m):
        new = HEADINGS.get(m[2].strip().replace("’", "'"))
        return m[0] if new is None else (f"{m[1]} {new}" if new else "")
    return re.sub(r"^(#{2,3}) (?:\d+[.)]\s*)?(.+)$", swap, text, flags=re.M)


def split_h2(text):
    """[(heading, body)] with ## inside code fences left alone. First item is the preamble."""
    parts, head, buf, fenced = [], "", [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            parts.append((head, "\n".join(buf).strip()))
            head, buf = re.sub(r"^\d+[.)]\s*", "", line[3:].strip()), []
        else:
            buf.append(line)
    parts.append((head, "\n".join(buf).strip()))
    return parts


def tidy_title(t):
    """File names come from notification titles; drop their status words."""
    t = re.sub(r"^(YES|New)\s+", "", t.replace("_", " ").strip())
    t = re.sub(r"\s+(ready|drafted|defined)$", "", t, flags=re.I)
    return t[:1].upper() + t[1:]


def topics_for(title, body):
    title, body = title.lower(), plain(body).lower()
    words = max(150, len(body.split()))
    score = {}
    for _, slug, _, pat in TOPICS:
        score[slug] = 10 * len(set(re.findall(pat, title))) + 250 * len(re.findall(pat, body)) / words
    best = max(score.values())
    ranked = sorted(score, key=lambda s: -score[s])
    return [s for i, s in enumerate(ranked) if i == 0 or (i < 3 and score[s] >= 4 and score[s] >= best * 0.5)]


def drop_interview(body):
    return re.sub(r"^\*\*Interview talking point:?\*\*.*(?:\n(?!\n|\*\*).*)*", "", body, flags=re.M)


def load(kind):
    pages, used = [], set()
    for path in sorted((CONTENT / kind).glob("*.md")):
        m = NAME_RE.match(path.name)
        try:
            date = dt.date(2000 + int(m[3]), int(m[2]), int(m[1]))
        except (TypeError, ValueError):
            print(f"  skipped, name is not DDMMYY-Title.md: {path.name}")
            continue
        text = clean(path.read_text(encoding="utf-8", errors="replace"))
        focus = re.search(r"\*\*Focus:\*\*\s*(.+)", text)
        text = re.sub(r"\A\s*#\s.*\n", "", text)
        text = re.sub(r"^\*\*(Generated|Focus):\*\*.*\n?", "", text, flags=re.M)
        blocks = split_h2(reword(text))
        if HIDE_SUCCESS_CRITERIA:
            blocks = [b for b in blocks if b[0] != "Check your understanding"]
        if kind == "leadership":  # lead with the idea, not the news round-up
            blocks.sort(key=lambda b: 0 if not b[0] else LEADERSHIP_ORDER.index(b[0]) + 1 if b[0] in LEADERSHIP_ORDER else 9)
        if HIDE_INTERVIEW:
            blocks = [(h, drop_interview(b)) for h, b in blocks if not h.lower().startswith("interview")]
        slug = f"{date.isoformat()}-{slugify(m[4].replace('_', ' '))}"
        while slug in used:
            slug += "-2"
        used.add(slug)
        page = dict(kind=kind, date=date, title=tidy_title(m[4]), focus=focus[1].strip() if focus else "",
                    blocks=blocks, url=f"{kind}/{slug}/", words=len(text.split()))
        if kind == "digest":
            page["stories"] = stories(page)
            page["title"] = day(date)
            page["topics"] = list(dict.fromkeys(t for s in page["stories"] for t in s["topics"][:1]))
            heads = [s["title"] for s in page["stories"]]
            page["desc"] = shorten("; ".join(heads), 200) if heads else SECTIONS[kind][1]
        else:
            page["topics"] = topics_for(page["title"] + " " + page["focus"], text)
            page["desc"] = page["focus"] or shorten(plain(text))
        pages.append(page)
    pages.sort(key=lambda p: (p["date"], p["url"]), reverse=True)
    return pages


def stories(page):
    found = []
    for head, body in page["blocks"]:
        if not head or head == "One thing to learn" or head.lower().startswith("interview"):
            continue
        first = body.strip().split("\n\n")[0]
        title = plain(head)
        base = f'articles/{page["date"].isoformat()}-{slugify(title, 60)}'
        found.append(dict(kind="story", title=title, date=page["date"], body=body, topics=topics_for(title, body),
                          desc=shorten(plain(first), 210), url=base + "/", blocks=[("", body)], words=len(body.split()),
                          day_url=page["url"]))
    return found


def load_guides():
    out = []
    for path in sorted((CONTENT / "guides").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = re.search(r"^# (.+)", text, re.M)[1].strip()
        lead = re.search(r"^> (.+)", text, re.M)
        text = re.sub(r"\A\s*# .+\n", "", text)
        text = re.sub(r"^> .+\n", "", text, count=1, flags=re.M)
        out.append(dict(kind="guides", title=title, desc=lead[1] if lead else shorten(plain(text)),
                        blocks=split_h2(text), topics=topics_for(title, text), words=len(text.split()),
                        url=f"guides/{slugify(re.sub(r'^[0-9]+-', '', path.stem))}/"))
    return out


# ---------------------------------------------------------------- page parts
def day(d):
    return f"{d.day} {d.strftime('%B %Y')}"


def short_day(d):
    return f"{d.day} {d.strftime('%b')}"


def link(root, url):
    path, _, frag = url.partition("#")
    return esc((root + path or "./") + (f"#{frag}" if frag else ""))


def write(path, title, desc, body, active="", cls="", head="", ogtype="website"):
    """path is the page's folder, for example 'digest/' or '' for the home page."""
    root = "../" * path.count("/")
    items = [("digest/", "Articles"), ("leadership/", "Leadership"), ("topics/", "Topics"), ("radar/", "Radar")]
    nav = "".join(f'<a href="{link(root, u)}"{" aria-current=page" if u == active else ""}>{n}</a>' for u, n in items)
    page = BASE
    for key, val in dict(NAV=nav, HEAD=head, CLASS=cls, TITLE=esc(title), DESC=esc(shorten(desc, 200)), OGTYPE=ogtype,
                         CANONICAL=SITE_URL + path, VER=VER, HOME=root or "./", ROOT=root, BODY=body).items():
        page = page.replace("{{" + key + "}}", val)
    out = OUT / path / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")


def topic_links(root, slugs):
    return "".join(f'<a class="topic" href="{link(root, f"topics/{s}/")}">{TOPIC[s][0]}</a>' for s in slugs)


def article(page, root, env):
    """Body HTML plus the entries for the 'On this page' list."""
    parts, toc = [], []
    for head, body in page["blocks"]:
        if not head:
            html_ = to_html(body, env)
            for title in re.findall(r"<h3>(.*?)</h3>", html_):
                sid = slugify(plain(html.unescape(re.sub("<.*?>", "", title))))
                toc.append((sid, html.unescape(re.sub("<.*?>", "", title))))
                html_ = html_.replace(f"<h3>{title}</h3>", f'<h2 id="{sid}">{title}</h2>', 1)
            html_ = re.sub(r'<h2 id="try-this">(.*?)</h2>(.*?)(?=<h2|\Z)', r'<aside class="takeaway" id="try-this"><h2>\1</h2>\2</aside>', html_, flags=re.S)
            parts.append(html_)
            continue
        sid = slugify(plain(head))
        toc.append((sid, plain(head)))
        inner = to_html(body, env)
        if head in ("My Engineering Takeaway", "Try this"):
            parts.append(f'<aside class="takeaway" id="{sid}"><h2>Try this</h2>{inner}</aside>')
            toc[-1] = (sid, "Try this")
            continue
        parts.append(f'<section id="{sid}"><h2><a class="anchor" href="#{sid}">{inline(head)}</a></h2>{inner}</section>')
    return "".join(parts), toc


def meta_line(p):
    when = f'<time datetime="{p["date"].isoformat()}">{day(p["date"])}</time>, ' if "date" in p else ""
    return f'{when}{max(1, round(p["words"] / 220))} min read'


def build_page(page, newer, older, pool):
    root = "../" * page["url"].count("/")
    env = {}
    body, toc = article(page, root, env)
    kind = page["kind"]
    parent = {"story": ("digest/", "Articles"), "leadership": ("leadership/", "Leadership"), "guides": ("guides/", "Guides")}[kind]
    # a story opens with its own first paragraph, so a standfirst would only repeat it
    sub = "" if kind == "story" else f'<p class="standfirst">{esc(page["desc"])}</p>'
    contents = "".join(f'<li><a href="#{i}">{esc(t)}</a></li>' for i, t in toc)
    toc_html = f'<nav class="toc" aria-label="On this page"><details open><summary>On this page</summary><ul>{contents}</ul></details></nav>' if len(toc) > 1 else ""
    topic = page["topics"][0]
    skip = {page["url"]} | {p["url"] for p in (newer, older) if p}
    related = [p for p in sorted(pool, key=lambda p: p["kind"] == "guides") if topic in p["topics"] and p["url"] not in skip][:3]
    rel = f'<section class="related"><h2>More on {TOPIC[topic][0]}</h2>{posts(related, root)}</section>' if related else ""
    pager = ""
    if newer or older:
        def cell(p, rel_, word):
            if not p:
                return "<span></span>"
            return f'<a rel="{rel_}" href="{link(root, p["url"])}"><small>{word}</small>{esc(p["title"])}</a>'
        pager = f'<nav class="pager" aria-label="Previous and next">{cell(older, "prev", "Previous article")}{cell(newer, "next", "Next article")}</nav>'
    same_day = f'<p class="sameday"><a href="{link(root, page["day_url"])}">Everything from {day(page["date"])}</a></p>' if kind == "story" else ""
    html_body = (f'<header class="head withcover"><div><nav class="crumbs" aria-label="Breadcrumb"><a href="{link(root, parent[0])}">{parent[1]}</a></nav>'
                 f'<h1>{esc(page["title"])}</h1>{sub}<p class="meta">{meta_line(page)}</p>'
                 f'<p class="topics">{topic_links(root, page["topics"])}</p></div>{cover(topic, page["url"])}</header>{toc_html}'
                 f'<article class="prose">{body}{same_day}</article><div class="after">{pager}{rel}</div>')
    ld = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": page["title"],
          "description": page["desc"], "url": SITE_URL + page["url"]}
    if "date" in page:
        ld["datePublished"] = page["date"].isoformat()
    head = '<script type="application/ld+json">' + json.dumps(ld).replace("</", "<\\/") + "</script>"
    if env.get("mermaid"):
        head += f'<script type="module" src="{root}assets/diagrams.js?v={VER}"></script>'
    write(page["url"], f'{page["title"]} | AI Engineering Radar', page["desc"], html_body, active=parent[0], cls="reading",
          head=head, ogtype="article")


def build_day(d):
    """One page per digest file: that day's articles and its closing note."""
    root, env = "../../", {}
    note = "".join(f'<section id="note" class="prose"><h2>{esc(h)}</h2>{to_html(b, env)}</section>' for h, b in d["blocks"] if h == "One thing to learn")
    write(d["url"], f'{d["title"]} | AI Engineering Radar', d["desc"],
          f'<header class="head"><nav class="crumbs" aria-label="Breadcrumb"><a href="../">Articles</a></nav><h1>{d["title"]}</h1></header>'
          f'{posts(d["stories"], root, ids=True)}{note}', active="digest/", cls="index")


def posts(items, root, ids=False):
    out = []
    for p in items:
        url, t = link(root, p["url"]), p["topics"][0]
        mark = f' id="{slugify(p["title"])}"' if ids else ""
        out.append(f'<li{mark}><a class="thumb" href="{url}" tabindex="-1" aria-hidden="true">{cover(t, p["url"])}</a><div><h3><a href="{url}">{esc(p["title"])}</a></h3>'
                   f'<p>{esc(p["desc"])}</p><p class="meta">{meta_line(p)} <a href="{link(root, f"topics/{t}/")}">{TOPIC[t][0]}</a></p></div></li>')
    return f'<ul class="posts">{"".join(out)}</ul>'


def rows(items, root, desc=False):
    out = []
    for it in items:
        when = f'<time datetime="{it["date"].isoformat()}">{short_day(it["date"])}</time>' if "date" in it else "<span>Guide</span>"
        kind = {"story": "Article", "leadership": "Leadership", "guides": "Guide"}.get(it["kind"], "")
        d = f'<p>{esc(it["desc"])}</p>' if desc else ""
        out.append(f'<li>{when}<div><a href="{link(root, it["url"])}">{esc(it["title"])}</a>{d}</div><span class="kind">{kind}</span></li>')
    return f'<ul class="rows">{"".join(out)}</ul>'


def by_month(pages):
    months = {}
    for p in pages:
        months.setdefault(p["date"].strftime("%B %Y"), []).append(p)
    return months


def build_listing(kind, pages):
    root = "../"
    label, blurb = SECTIONS[kind]
    months = by_month(pages)
    jump = "".join(f'<a href="#{slugify(m)}">{m} <span>{len(ps)}</span></a>' for m, ps in months.items())
    parts = [f'<header class="head"><h1>{label}</h1><p class="standfirst">{blurb}</p></header>',
             f'<nav class="months" aria-label="Months">{jump}</nav><div class="listing">']
    if not pages:
        parts.append(f"<p>No entries yet. Add a file to content/{kind}/ and push.</p>")
    for m, ps in months.items():
        parts.append(f'<section id="{slugify(m)}"><h2>{m}</h2><ol class="days">')
        for p in ps:
            date = f'<a class="date" href="{link(root, p["url"])}"><time datetime="{p["date"].isoformat()}"><b>{p["date"].day}</b> {p["date"].strftime("%a")}</time></a>'
            if kind == "digest":
                inner = "<ul>" + "".join(f'<li><a href="{link(root, s["url"])}">{esc(s["title"])}</a></li>' for s in p["stories"]) + "</ul>"
            else:
                inner = f'<div><a class="lesson" href="{link(root, p["url"])}">{esc(p["title"])}</a><p>{esc(p["desc"])}</p></div>'
            parts.append(f"<li>{date}{inner}</li>")
        parts.append("</ol></section>")
    parts.append("</div>")
    write(f"{kind}/", f"{label} | AI Engineering Radar", blurb, "".join(parts), active=f"{kind}/", cls="index")


def build_topics(pool):
    cards = []
    for name, slug, blurb, _ in TOPICS:
        items = [p for p in pool if slug in p["topics"]]
        cards.append(f'<li>{cover(slug, slug)}<a href="{link("../", f"topics/{slug}/")}">{name}</a><p>{blurb}</p><span>{len(items)} articles</span></li>')
        groups = [("Guides", "guides"), ("Leadership", "leadership"), ("Articles", "story")]
        body = "".join(f"<section><h2>{h}</h2>{rows([i for i in items if i['kind'] == k], '../../', True)}</section>"
                       for h, k in groups if any(i["kind"] == k for i in items))
        write(f"topics/{slug}/", f"{name} | AI Engineering Radar", blurb,
              f'<header class="head"><nav class="crumbs" aria-label="Breadcrumb"><a href="../../">Home</a> / <a href="../">Topics</a></nav>'
              f'<h1>{name}</h1><p class="standfirst">{blurb}</p></header><div class="listing">{body}</div>', active="topics/", cls="index")
    write("topics/", "Topics | AI Engineering Radar", "Pick a subject and read everything on it.",
          f'<header class="head"><h1>Topics</h1><p class="standfirst">Pick a subject and read everything on it.</p></header>'
          f'<ul class="topicgrid">{"".join(cards)}</ul>', active="topics/", cls="index")


# ---------------------------------------------------------------- the radar
def radar(items, latest):
    """Each mark is a story or lesson. Direction is its topic, distance is its age."""
    size, outer, inner = 640, 262, 52
    c, step = size / 2, 360 / len(TOPICS)

    def xy(r, deg):
        a = math.radians(deg - 90)
        return c + r * math.cos(a), c + r * math.sin(a)

    def radius(age):
        return inner + (age + 0.5) / RADAR_DAYS * (outer - inner)

    s = [f'<svg class="radar" viewBox="0 0 {size} {size}" role="group" aria-label="Radar of recent entries by topic">']
    for week in range(RADAR_DAYS // 7, 0, -1):
        r = inner + week * 7 / RADAR_DAYS * (outer - inner)
        s.append(f'<circle class="ring w{week}" cx="{c}" cy="{c}" r="{r:.1f}"/>')
    s.append(f'<circle class="hub" cx="{c}" cy="{c}" r="{inner}"/>')
    for i in range(len(TOPICS)):
        (x1, y1), (x2, y2) = xy(inner, i * step), xy(outer, i * step)
        s.append(f'<line class="spoke" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>')
    for i, (name, slug, _, _) in enumerate(TOPICS):
        a0, a1 = i * step + 1, (i + 1) * step - 1
        r = outer + 14
        flip = 90 < (a0 + a1) / 2 < 270  # keep the lower labels the right way up
        if flip:
            r += 11
            (x1, y1), (x2, y2), sweep = xy(r, a1), xy(r, a0), 0
        else:
            (x1, y1), (x2, y2), sweep = xy(r, a0), xy(r, a1), 1
        s.append(f'<path id="arc{i}" d="M{x1:.1f} {y1:.1f}A{r} {r} 0 0 {sweep} {x2:.1f} {y2:.1f}" fill="none"/>'
                 f'<a href="../topics/{slug}/"><text class="sector"><textPath href="#arc{i}" startOffset="50%" text-anchor="middle">{name}</textPath></text></a>')
    placed = []
    for i, (_, slug, _, _) in enumerate(TOPICS):
        for it in [p for p in items if p["topics"][0] == slug]:
            r = radius((latest - it["date"]).days)
            pad = min(step / 2 - 1, math.degrees(11 / r))
            lo, hi = i * step + pad, (i + 1) * step - pad
            seed = int(hashlib.md5(it["url"].encode()).hexdigest(), 16) % 97 / 97
            best = None
            for n in range(60):  # try spots across the sector and keep the roomiest
                deg = lo + ((seed + n * 0.618) % 1) * (hi - lo)
                p = xy(r, deg)
                gap = min((math.dist(p, q) for q in placed), default=99)
                if best is None or gap > best[0]:
                    best = (gap, p)
                if gap > 17:
                    break
            x, y = best[1]
            placed.append((x, y))
            mark = (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5.6"/>' if it["kind"] == "story" else
                    f'<rect x="{x - 5:.1f}" y="{y - 5:.1f}" width="10" height="10" transform="rotate(45 {x:.1f} {y:.1f})"/>')
            s.append(f'<a class="blip {it["kind"]}" tabindex="-1" href="{link("../", it["url"])}" data-date="{short_day(it["date"])}" '
                     f'data-title="{esc(it["title"])}" aria-label="{esc(it["title"])}"><circle class="hit" cx="{x:.1f}" cy="{y:.1f}" r="9"/>{mark}</a>')
    s.append(f'<text class="now" x="{c}" y="{c - 3}" text-anchor="middle">{latest.day}</text>'
             f'<text class="nowm" x="{c}" y="{c + 17}" text-anchor="middle">{latest.strftime("%b")}</text></svg>')
    return "".join(s)


def build_radar(pool):
    dated = [p for p in pool if "date" in p]
    if not dated:
        return
    latest = max(p["date"] for p in dated)
    recent = sorted((p for p in dated if (latest - p["date"]).days < RADAR_DAYS), key=lambda p: p["date"], reverse=True)
    write("radar/", "Radar | AI Engineering Radar", "Recent articles plotted by topic and age.",
          f'<header class="head"><h1>Radar</h1><p class="standfirst">Every recent article by topic. Newest at the centre, and each ring is one week.</p></header>'
          f'<div class="scope">{radar(recent, latest)}<p class="readout" aria-hidden="true"><span class="legend"><i class="c"></i>Article <i class="d"></i>Leadership</span>'
          f'<span class="hint">Point at a mark to see its title.</span></p></div>', active="radar/", cls="index")


def build_home(lessons, guides, stream, pool):
    """The blog: newest article first, PER_PAGE at a time, at / then page/2/, page/3/ and so on."""
    chunks = [stream[i:i + PER_PAGE] for i in range(0, len(stream), PER_PAGE)] or [[]]
    for n, chunk in enumerate(chunks, 1):
        path = "" if n == 1 else f"page/{n}/"
        root = "../" * path.count("/")
        side = "".join(f'<li><a href="{link(root, f"topics/{t[1]}/")}">{t[0]}</a> <span>{sum(t[1] in p["topics"] for p in pool)}</span></li>' for t in TOPICS)
        aside = (f'<aside class="side"><h2>Topics</h2><ul class="lessons count">{side}</ul>'
                 f'<h2>Leadership</h2><ul class="lessons">' + "".join(f'<li><a href="{link(root, p["url"])}">{esc(p["title"])}</a></li>' for p in lessons[:5]) +
                 f'</ul><h2>Start with these</h2><ul class="lessons">' + "".join(f'<li><a href="{link(root, g["url"])}">{esc(g["title"])}</a></li>' for g in guides) + "</ul></aside>")
        top = f'<header class="mast"><h1>{TAGLINE}</h1><p>New articles most days, on the tools, patterns and habits that hold up in real engineering.</p></header>'
        if n == 1 and chunk:
            p, chunk = chunk[0], chunk[1:]
            u = link(root, p["url"])
            top += (f'<article class="feature"><a class="thumb" href="{u}" tabindex="-1" aria-hidden="true">{cover(p["topics"][0], p["url"])}</a>'
                    f'<div><h2><a href="{u}">{esc(p["title"])}</a></h2><p>{esc(p["desc"])}</p><p class="meta">{meta_line(p)} '
                    f'<a href="{link(root, "topics/" + p["topics"][0] + "/")}">{TOPIC[p["topics"][0]][0]}</a></p></div></article>')
        elif n > 1:
            top = f'<header class="head"><h1>Older articles</h1><p class="meta">Page {n} of {len(chunks)}</p></header>'
        newer = f'<a rel="prev" href="{link(root, "" if n == 2 else f"page/{n - 1}/")}">Newer articles</a>' if n > 1 else "<span></span>"
        older = f'<a rel="next" href="{link(root, f"page/{n + 1}/")}">Older articles</a>' if n < len(chunks) else "<span></span>"
        body = f'{top}<div class="stream"><div>{posts(chunk, root)}<nav class="pages" aria-label="Pages">{newer}<span>Page {n} of {len(chunks)}</span>{older}</nav></div>{aside}</div>'
        write(path, "AI Engineering Radar" + (f", page {n}" if n > 1 else f": {TAGLINE.lower().replace('ai ', 'AI ')}"),
              "Notes on building software with AI agents. New articles most days.", body, cls="home")
    return len(chunks)


# ---------------------------------------------------------------- search, feed, sitemap
def build_search(pool):
    index = []
    for p in pool:
        text = " ".join(h + " " + b for h, b in p["blocks"])
        words = sorted(set(re.findall(r"[a-z0-9][a-z0-9.+#-]{1,}", plain(text).lower())))
        index.append(dict(t=p["title"], u=link("", p["url"]).replace("&#x27;", "'"), d=short_day(p["date"]) if "date" in p else "",
                          k={"story": "Article", "leadership": "Leadership"}.get(p["kind"], "Guide"), x=p["desc"],
                          g=" ".join(TOPIC[t][0] for t in p["topics"]), w=" ".join(w.rstrip(".-") for w in words)))
    (OUT / "search.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    write("search/", "Search | AI Engineering Radar", "Search every article and guide.",
          '<header class="head"><h1>Search</h1><form class="bigfind" role="search"><input id="q" name="q" type="search" autofocus '
          'placeholder="Try worktrees, BigQuery or hooks" aria-label="Search every article and guide"></form>'
          '<p id="count" class="meta" role="status"></p></header><div class="listing"><ul id="results" class="rows"></ul></div>',
          cls="index searchpage", head='<meta name="robots" content="noindex">')


def build_meta(pages, paths):
    urls = "".join(f"<url><loc>{SITE_URL}{u}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</url>" for u, d in paths)
    (OUT / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>', encoding="utf-8")
    items = "".join(
        f'<item><title>{esc(p["title"])}</title><link>{SITE_URL}{p["url"]}</link><guid>{SITE_URL}{p["url"]}</guid>'
        f'<pubDate>{p["date"].strftime("%a, %d %b %Y")} 06:30:00 +0000</pubDate><description>{esc(p["desc"])}</description></item>'
        for p in sorted(pages, key=lambda p: p["date"], reverse=True)[:30])
    (OUT / "feed.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>AI Engineering Radar</title><link>{SITE_URL}</link>'
                                  f"<description>Notes on building software with AI agents.</description>{items}</channel></rss>", encoding="utf-8")
    # GitHub shows 404.html at any depth, so its links must be absolute
    write("404/", "Page not found | AI Engineering Radar", "Page not found.",
          '<header class="head"><h1>That page isn’t here</h1><p class="standfirst">The link may be old. Search for the title, or start from the '
          '<a href="../">latest articles</a> or <a href="../topics/">topics</a>.</p></header>', cls="index",
          head='<meta name="robots" content="noindex">')
    page = (OUT / "404" / "index.html").read_text(encoding="utf-8").replace('"../', f'"{SITE_URL}')
    shutil.rmtree(OUT / "404")
    (OUT / "404.html").write_text(page, encoding="utf-8")


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(ROOT / "assets", OUT / "assets", ignore=shutil.ignore_patterns(".DS_Store"))
    (OUT / ".nojekyll").touch()
    digests, lessons, guides = load("digest"), load("leadership"), load_guides()
    pool = guides + sorted([s for d in digests for s in d["stories"]] + lessons, key=lambda p: p["date"], reverse=True)
    articles = [st for d in digests for st in d["stories"]]
    for group in (articles, lessons):
        for i, p in enumerate(group):
            build_page(p, group[i - 1] if i else None, group[i + 1] if i + 1 < len(group) else None, pool)
    for d in digests:
        build_day(d)
    for g in guides:
        build_page(g, None, None, pool)
    build_listing("digest", digests)
    build_listing("leadership", lessons)
    write("guides/", "Guides | AI Engineering Radar", "Short explanations that stay useful.",
          '<header class="head"><h1>Guides</h1><p class="standfirst">Good places to start.</p></header>'
          f'<div class="listing">{rows(guides, "../", True)}</div>', active="guides/", cls="index")
    build_topics(pool)
    build_radar(pool)
    stream = sorted(articles + lessons, key=lambda p: p["date"], reverse=True)
    build_home(lessons, guides, stream, pool)
    build_search(pool)
    paths = [("", ""), ("digest/", ""), ("leadership/", ""), ("topics/", ""), ("guides/", ""), ("radar/", "")]
    paths += [(f"topics/{t[1]}/", "") for t in TOPICS] + [(g["url"], "") for g in guides]
    paths += [(p["url"], p["date"].isoformat()) for p in digests + stream]
    build_meta(stream, paths)
    print(f"Built {len(articles)} articles, {len(lessons)} leadership posts and {len(guides)} guides into _site/")


def serve():
    import functools
    import http.server
    import webbrowser
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT))
    print("Preview at http://localhost:8000  (Ctrl+C to stop)")
    webbrowser.open("http://localhost:8000")
    http.server.ThreadingHTTPServer(("127.0.0.1", 8000), handler).serve_forever()


if __name__ == "__main__":
    main()
    if "--serve" in sys.argv:
        serve()
