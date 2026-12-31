#!/usr/bin/env python3
"""Build the AI Engineering Radar site from the Markdown files in content/.

    pip3 install -r requirements.txt
    python3 build.py            # writes the site to _site/
    python3 build.py --serve    # builds, then opens a preview at localhost:8000

content/digest/DDMMYY-Title.md       one page per day, several stories per page
content/leadership/DDMMYY-Title.md   one lesson per page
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

# ---------------------------------------------------------------- settings
SITE_URL = "https://varaganiv.github.io/ai-engineering-radar/"
HIDE_INTERVIEW = True  # True removes interview challenges and talking points
RADAR_DAYS = 28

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
    "digest": ("Digest", "The three or four posts worth your time each day: what happened, how it works and what to try."),
    "leadership": ("Leadership", "A daily lesson for engineering leaders, with a 20-minute exercise."),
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
        score[slug] = 6 * len(set(re.findall(pat, title))) + 250 * len(re.findall(pat, body)) / words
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
        blocks = split_h2(text)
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
            page["title"] = f"Digest for {day(date)}"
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
        if not head or head.lower().startswith(("daily engineering", "interview")):
            continue
        first = re.sub(r"\A#{3}\s.*\n", "", body).strip().split("\n\n")[0]
        title = plain(head)
        found.append(dict(kind="story", title=title, date=page["date"], body=body, topics=topics_for(title, body),
                          desc=shorten(plain(first)), url=f'{page["url"]}#{slugify(title)}'))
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
    if path.endswith("/") or not path:
        path += "index.html"
    return esc(root + path + (f"#{frag}" if frag else ""))


def write(path, title, desc, body, active="", cls="", head="", ogtype="website"):
    """path is the page's folder, for example 'digest/' or '' for the home page."""
    root = "../" * path.count("/")
    items = [("digest/", "Digest"), ("leadership/", "Leadership"), ("topics/", "Topics"), ("guides/", "Guides")]
    nav = "".join(f'<a href="{link(root, u)}"{" aria-current=page" if u == active else ""}>{n}</a>' for u, n in items)
    page = BASE
    for key, val in dict(NAV=nav, HEAD=head, CLASS=cls, TITLE=esc(title), DESC=esc(shorten(desc, 200)), OGTYPE=ogtype,
                         CANONICAL=SITE_URL + path, VER=VER, ROOT=root, BODY=body).items():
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
        body = re.sub(r"^### ELI15\s*$", "### In plain terms", body, flags=re.M)
        if not head:
            parts.append(to_html(body, env))
            continue
        sid = slugify(plain(head))
        toc.append((sid, plain(head)))
        inner = to_html(body, env)
        # the takeaway is the part people come back for, so it gets its own panel
        inner = re.sub(r"<h3>(My Engineering Takeaway)</h3>(.*?)(?=<h3>|\Z)",
                       r'<aside class="takeaway"><h3>\1</h3>\2</aside>', inner, flags=re.S)
        if head == "My Engineering Takeaway":
            parts.append(f'<aside class="takeaway" id="{sid}"><h2>{inline(head)}</h2>{inner}</aside>')
            continue
        cls = ' class="discovery"' if head.lower().startswith("daily engineering") else ""
        parts.append(f'<section id="{sid}"{cls}><h2><a class="anchor" href="#{sid}">{inline(head)}</a></h2>{inner}</section>')
    return "".join(parts), toc


def build_page(page, newer, older, pool):
    root = "../" * page["url"].count("/")
    env = {}
    body, toc = article(page, root, env)
    kind = page["kind"]
    label = SECTIONS[kind][0] if kind in SECTIONS else "Guides"
    minutes = max(1, round(page["words"] / 220))
    when = f'<time datetime="{page["date"].isoformat()}">{day(page["date"])}</time>, ' if kind == "leadership" else ""
    sub = "" if kind == "digest" else f'<p class="standfirst">{esc(page["desc"])}</p>'
    meta = f'<p class="meta">{when}{minutes} minute read</p>'
    contents = "".join(f'<li><a href="#{i}">{esc(t)}</a></li>' for i, t in toc)
    toc_html = f'<nav class="toc" aria-label="On this page"><details open><summary>On this page</summary><ul>{contents}</ul></details></nav>' if toc else ""
    mine = {page["url"]} | {s["url"] for s in page.get("stories", [])}
    main_topic = page["topics"][0]
    related = [p for p in pool if main_topic in p["topics"][:1] and p["url"] not in mine][:4]
    rel = ""
    if related:
        rel = f'<section class="related"><h2>More on {TOPIC[main_topic][0]}</h2>{rows(related, root)}</section>'
    pager = ""
    if newer or older:
        def cell(p, rel_, word):
            if not p:
                return "<span></span>"
            return f'<a rel="{rel_}" href="{link(root, p["url"])}"><small>{word}</small>{esc(p["title"])}</a>'
        pager = f'<nav class="pager" aria-label="Previous and next">{cell(older, "prev", "Older")}{cell(newer, "next", "Newer")}</nav>'
    html_body = (f'<header class="head"><nav class="crumbs" aria-label="Breadcrumb"><a href="{link(root, "")}">Home</a> / '
                 f'<a href="{link(root, kind + "/")}">{label}</a></nav><h1>{esc(page["title"])}</h1>{sub}{meta}'
                 f'<p class="topics">{topic_links(root, page["topics"])}</p></header>{toc_html}'
                 f'<article class="prose">{body}</article><div class="after">{pager}{rel}</div>')
    ld = {"@context": "https://schema.org", "@type": "Article", "headline": page["title"],
          "description": page["desc"], "url": SITE_URL + page["url"]}
    if "date" in page:
        ld["datePublished"] = page["date"].isoformat()
    head = '<script type="application/ld+json">' + json.dumps(ld).replace("</", "<\\/") + "</script>"
    if env.get("mermaid"):
        head += f'<script type="module" src="{root}assets/diagrams.js?v={VER}"></script>'
    seo = page["title"]
    if kind == "digest" and page["stories"]:
        seo = f'{page["stories"][0]["title"]} | Digest, {day(page["date"])}'
    write(page["url"], f"{seo} | AI Engineering Radar", page["desc"], html_body, active=kind + "/", cls="reading",
          head=head, ogtype="article")


def rows(items, root, desc=False):
    out = []
    for it in items:
        when = f'<time datetime="{it["date"].isoformat()}">{short_day(it["date"])}</time>' if "date" in it else "<span>Guide</span>"
        kind = {"story": "Digest", "leadership": "Lesson", "guides": "Guide"}.get(it["kind"], "")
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
        cards.append(f'<li><a href="{link("../", f"topics/{slug}/")}">{name}</a><p>{blurb}</p><span>{len(items)} entries</span></li>')
        groups = [("Guides", "guides"), ("Lessons", "leadership"), ("From the digest", "story")]
        body = "".join(f"<section><h2>{h}</h2>{rows([i for i in items if i['kind'] == k], '../../', True)}</section>"
                       for h, k in groups if any(i["kind"] == k for i in items))
        write(f"topics/{slug}/", f"{name} | AI Engineering Radar", blurb,
              f'<header class="head"><nav class="crumbs" aria-label="Breadcrumb"><a href="../../index.html">Home</a> / <a href="../index.html">Topics</a></nav>'
              f'<h1>{name}</h1><p class="standfirst">{blurb}</p></header><div class="listing">{body}</div>', active="topics/", cls="index")
    write("topics/", "Topics | AI Engineering Radar", "Every story, lesson and guide, grouped by subject.",
          f'<header class="head"><h1>Topics</h1><p class="standfirst">Every story, lesson and guide, grouped by subject.</p></header>'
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
                 f'<a href="topics/{slug}/index.html"><text class="sector"><textPath href="#arc{i}" startOffset="50%" text-anchor="middle">{name}</textPath></text></a>')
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
            s.append(f'<a class="blip {it["kind"]}" tabindex="-1" href="{link("", it["url"])}" data-date="{short_day(it["date"])}" '
                     f'data-title="{esc(it["title"])}" aria-label="{esc(it["title"])}"><circle class="hit" cx="{x:.1f}" cy="{y:.1f}" r="9"/>{mark}</a>')
    s.append(f'<text class="now" x="{c}" y="{c - 3}" text-anchor="middle">{latest.day}</text>'
             f'<text class="nowm" x="{c}" y="{c + 17}" text-anchor="middle">{latest.strftime("%b")}</text></svg>')
    return "".join(s)


def build_home(digests, lessons, guides, pool):
    dated = [p for p in pool if "date" in p]
    if dated:
        latest = max(p["date"] for p in dated)
        recent = sorted((p for p in dated if (latest - p["date"]).days < RADAR_DAYS), key=lambda p: p["date"], reverse=True)
        chart = radar(recent, latest)
        cap = (f'<p class="readout" aria-hidden="true"><span class="legend"><i class="c"></i>Digest story <i class="d"></i>Lesson</span>'
               f'<span class="hint">Newest at the centre. Each ring is one week.</span></p>')
    else:
        chart = cap = ""
    parts = [f'<section class="hero"><div class="intro"><h1>Four weeks of AI engineering on one chart</h1>'
             f'<p class="standfirst">A daily digest and a daily lesson on building software with AI agents. Pick a mark, a topic or today’s stories.</p>'
             f'<p class="go"><a class="button" href="{link("", digests[0]["url"]) if digests else "digest/index.html"}">Read the latest digest</a>'
             f'<a href="topics/index.html">Browse by topic</a></p></div><div class="scope">{chart}{cap}</div></section>']
    if digests:
        d = digests[0]
        parts.append(f'<section class="latest"><div><h2><a href="{link("", d["url"])}">{esc(d["title"])}</a></h2><ul class="lead">' +
                     "".join(f'<li><a href="{link("", s["url"])}">{esc(s["title"])}</a><p>{esc(s["desc"])}</p></li>' for s in d["stories"]) + "</ul>"
                     f'<p><a href="digest/index.html">All {len(digests)} digests</a></p></div>')
        parts.append(f'<div class="side"><h2>Recent lessons</h2><ul class="lessons">' +
                     "".join(f'<li><time>{short_day(p["date"])}</time><a href="{link("", p["url"])}">{esc(p["title"])}</a></li>' for p in lessons[:6]) +
                     f'</ul><p><a href="leadership/index.html">All {len(lessons)} lessons</a></p>'
                     f'<h2>Guides</h2><ul class="lessons plain">' + "".join(f'<li><a href="{link("", g["url"])}">{esc(g["title"])}</a></li>' for g in guides) + "</ul></div></section>")
    write("", "AI Engineering Radar", "A daily digest and a daily lesson on building software with AI agents, indexed by topic.", "".join(parts), cls="home")


# ---------------------------------------------------------------- search, feed, sitemap
def build_search(pool):
    index = []
    for p in pool:
        text = p.get("body") or " ".join(h + " " + b for h, b in p["blocks"])
        words = sorted(set(re.findall(r"[a-z0-9][a-z0-9.+#-]{1,}", plain(text).lower())))
        index.append(dict(t=p["title"], u=link("", p["url"]).replace("&#x27;", "'"), d=short_day(p["date"]) if "date" in p else "",
                          k={"story": "Digest", "leadership": "Lesson"}.get(p["kind"], "Guide"), x=p["desc"],
                          g=" ".join(TOPIC[t][0] for t in p["topics"]), w=" ".join(w.rstrip(".-") for w in words)))
    (OUT / "search.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    write("search/", "Search | AI Engineering Radar", "Search every story, lesson and guide.",
          '<header class="head"><h1>Search</h1><form class="bigfind" role="search"><input id="q" name="q" type="search" autofocus '
          'placeholder="Try worktrees, BigQuery or hooks" aria-label="Search every story, lesson and guide"></form>'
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
                                  f"<description>A daily digest and lesson on building software with AI agents.</description>{items}</channel></rss>", encoding="utf-8")
    # GitHub shows 404.html at any depth, so its links must be absolute
    write("404/", "Page not found | AI Engineering Radar", "Page not found.",
          '<header class="head"><h1>That page isn’t here</h1><p class="standfirst">The link may be old. Search for the title, or start from the '
          '<a href="../digest/index.html">digest</a> or <a href="../topics/index.html">topics</a>.</p></header>', cls="index",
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
    for group in (digests, lessons):
        for i, p in enumerate(group):
            build_page(p, group[i - 1] if i else None, group[i + 1] if i + 1 < len(group) else None, pool)
    for g in guides:
        build_page(g, None, None, pool)
    build_listing("digest", digests)
    build_listing("leadership", lessons)
    write("guides/", "Guides | AI Engineering Radar", "Short explanations that stay useful.",
          '<header class="head"><h1>Guides</h1><p class="standfirst">Short explanations that stay useful after the news moves on.</p></header>'
          f'<div class="listing">{rows(guides, "../", True)}</div>', active="guides/", cls="index")
    build_topics(pool)
    build_home(digests, lessons, guides, pool)
    build_search(pool)
    paths = [("", ""), ("digest/", ""), ("leadership/", ""), ("topics/", ""), ("guides/", "")]
    paths += [(f"topics/{t[1]}/", "") for t in TOPICS] + [(g["url"], "") for g in guides]
    paths += [(p["url"], p["date"].isoformat()) for p in digests + lessons]
    build_meta(digests + lessons, paths)
    print(f"Built {len(digests)} digests ({sum(len(d['stories']) for d in digests)} stories), {len(lessons)} lessons, {len(guides)} guides into _site/")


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
