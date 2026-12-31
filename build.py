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
NEWS_DAYS = 14
CATCH_UP = (3, 7, 14, 30)  # choices on the catch-up page, in days
PER_PAGE = 15
TAGLINE = "Stay ahead of how software gets built"
INTRO = ("AI Engineering Radar follows the engineers and teams building with AI agents in the open. Each day it picks a few "
         "ideas worth your time, explains how they work and gives you something to try.")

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
    ("MCP and tools", "mcp-and-tools", "Connecting agents to the tools, data and events they need.",
     r"\bmcps?\b|tool calls?|tool definitions?|gateway|code mode|devtools|browser"),
    ("Skills and instructions", "skills-and-instructions", "The files and playbooks that teach agents how your team works.",
     r"\bskills?\b|agents\.md|claude\.md|playbooks?|\brules?\b|intent\.md|plan\.md"),
    ("Context and memory", "context-and-memory", "Giving agents the right information, and helping them keep it.",
     r"\bcontext\b|\btokens?\b|\bmemory\b|hand-?offs?|knowledge graph|code graph|codekb|grepping|\bkv\b|checkpoint files?|semantic"),
    ("Multi-agent teams", "multi-agent-teams", "Running several agents at once without them colliding.",
     r"multi-?agents?|parallel|worktrees?|orchestrat\w+|subagents?|collisions?|collide|concurrent|fleet|agent teams?|multiplayer|concord"),
    ("Harness and loops", "harness-and-loops", "The scaffolding around the model that makes it dependable.",
     r"harness\w*|\bloops?\b|\bhooks?\b|event-driven|wake up|\bevents?\b|factory|workflow engine|layers"),
    ("Review and verification", "review-and-verification", "Knowing the work is right before it ships.",
     r"review\w*|verif\w+|\bevals?\b|evaluation|\btests?\b|\bprs?\b|approv\w+|\bgates?\b|shift.left|claude ship|chaos monkey|observab\w+|tracing"),
    ("Google Cloud and data", "google-cloud-and-data", "Running agents and analytics on Google Cloud.",
     r"\bgcp\b|\bgke\b|google cloud|bigquery|gemini|substrate|compute engine|spanner\w*|data quality|analytics|pipelines?"),
    ("Governance and teams", "operating-model", "Who is accountable, what to measure and how roles change.",
     r"governance|governed|\bidentity\b|operating model|charter|maturity|transformation|organi[sz]ation\w*|baseline|readiness|leadership|productivity|\bsdlc\b|\bpolicy\b"),
]
TOPIC = {t[1]: t for t in TOPICS}
SECTIONS = {
    "digest": ("Articles", "Daily finds, newest first", "Three or four a day, from people building real things with coding agents. Scan the headlines and open what you need."),
    "leadership": ("Leadership", "Leading teams that build with agents", "Longer reads for engineering leaders on governance, measurement, platform choices and how roles change."),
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


def short_link(m):
    """Show a bare address as 'karthik on X' or 'github.com/owner/repo', not the whole URL."""
    host, _, path = re.sub(r"^https?://(www\.)?", "", m[0]).partition("/")
    bits = [p for p in path.split("?")[0].split("/") if p]
    if host in ("x.com", "twitter.com") and bits:
        label = "post on X" if bits[0] == "i" else f"@{bits[0]} on X"
    else:
        label = "/".join([host] + (bits[:2] if host == "github.com" else []))
    label = re.sub(r"([_*\[\]])", r"\\\1", label)
    return f"[{label}](<{m[0]}>)"


def autolink(text):
    """Wrap bare URLs in <> so they become links, leaving code and existing links alone."""
    parts = re.split(r"(```.*?```|`[^`\n]*`|\]\([^)]*\)|<https?://[^>]*>)", text, flags=re.S)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"https?://[^\s<>)\]]*[^\s<>)\].,;:!?*_'\"”’]", short_link, parts[i])
    return "".join(parts)


def to_html(text, env=None):
    return md.render(autolink(text), env if env is not None else {})


def inline(text):
    return md.renderInline(text)


def plain(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"\s*\([^()]*https?://[^()]*\)", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text))
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"[*_`#>|]", "", text)).strip()


def slugify(text, limit=70):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:limit].strip("-")


def shorten(text, n=170):
    """Cut at the end of a sentence where there is one, so previews read as finished text."""
    if len(text) <= n:
        return text.rstrip(":")
    ends = [m.end() for m in re.finditer(r"[a-z0-9)”\"’%][.!?][)”\"]?(?=\s+[A-Z@“\"])", text[:n + 60])]
    ends = [e for e in ends if e >= 60]
    if ends:
        return text[:ends[-1]]
    return text[:n].rsplit(" ", 1)[0].rstrip(",;:.–—- ") + "…"


# ---------------------------------------------------------------- reading files
# "file name without .md": ["headline", "one-line summary"]. Posts not listed use their file name.
TITLES = json.loads((CONTENT / "titles.json").read_text(encoding="utf-8")) if (CONTENT / "titles.json").exists() else {}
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
        if path.stem in TITLES and kind == "leadership":  # hand-written headline and summary
            page["title"], page["desc"] = TITLES[path.stem]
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
    items = [("new/", "New"), ("digest/", "Articles"), ("leadership/", "Leadership"), ("topics/", "Topics"), ("radar/", "Radar")]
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
                 f'<p class="topics">{topic_links(root, page["topics"])}</p><p class="tools"></p></div>{cover(topic, page["url"])}</header>{toc_html}'
                 f'<article class="prose" data-u="{page["url"]}">{body}{same_day}</article><div class="after">{pager}{rel}</div>')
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
        out.append(f'<li{mark} data-u="{p["url"]}"><a class="thumb" href="{url}" tabindex="-1" aria-hidden="true">{cover(t, p["url"])}</a><div><h3><a href="{url}">{esc(p["title"])}</a></h3>'
                   f'<p>{esc(p["desc"])}</p><a class="more" href="{url}">Read the full article</a>'
                   f'<p class="meta">{meta_line(p)} <a href="{link(root, f"topics/{t}/")}">{TOPIC[t][0]}</a></p></div></li>')
    return f'<ul class="posts">{"".join(out)}</ul>'


def rows(items, root, desc=False):
    out = []
    for it in items:
        when = f'<time datetime="{it["date"].isoformat()}">{short_day(it["date"])}</time>' if "date" in it else "<span>Guide</span>"
        kind = {"story": "Article", "leadership": "Leadership", "guides": "Guide"}.get(it["kind"], "")
        d = f'<p>{esc(it["desc"])}</p>' if desc else ""
        out.append(f'<li>{when}<div><a href="{link(root, it["url"])}">{esc(it["title"])}</a>{d}</div><span class="kind">{kind}</span></li>')
    return f'<ul class="rows">{"".join(out)}</ul>'


def swatch(slug):
    return f'<i class="sw t-{slug}"></i>'


def tag(root, p):
    t = p["topics"][0]
    return f'<a class="tag" href="{link(root, f"topics/{t}/")}">{TOPIC[t][0]}</a>'


def by_month(pages):
    months = {}
    for p in pages:
        months.setdefault(p["date"].strftime("%B %Y"), []).append(p)
    return months


def build_listing(kind, pages):
    root = "../"
    label, title, blurb = SECTIONS[kind]
    months = by_month(pages)
    jump = "".join(f'<a href="#{slugify(m)}">{m} <span>{len(ps)}</span></a>' for m, ps in months.items())
    parts = [f'<header class="head withcover"><div><h1>{title}</h1><p class="standfirst">{blurb}</p></div>'
             f'{cover("skills-and-instructions" if kind == "digest" else "operating-model", title)}</header>',
             f'<nav class="months" aria-label="Months">{jump}</nav><div class="listing">']
    if not pages:
        parts.append(f"<p>No entries yet. Add a file to content/{kind}/ and push.</p>")
    for m, ps in months.items():
        parts.append(f'<section id="{slugify(m)}"><h2>{m}</h2><ol class="days">')
        for p in ps:
            date = f'<a class="date" href="{link(root, p["url"])}"><time datetime="{p["date"].isoformat()}"><b>{p["date"].day}</b> {p["date"].strftime("%a")}</time></a>'
            if kind == "digest":
                inner = "<ul>" + "".join(f'<li>{swatch(s["topics"][0])}<a href="{link(root, s["url"])}">{esc(s["title"])}</a>{tag(root, s)}</li>' for s in p["stories"]) + "</ul>"
            else:
                inner = f'<div class="long">{tag(root, p)}<a class="lesson" href="{link(root, p["url"])}">{esc(p["title"])}</a><p>{esc(p["desc"])}</p></div>'
            parts.append(f"<li>{date}{inner}</li>")
        parts.append("</ol></section>")
    parts.append("</div>")
    write(f"{kind}/", f"{label} | AI Engineering Radar", blurb, "".join(parts), active=f"{kind}/", cls="index")


def build_topics(pool):
    cards = []
    for name, slug, blurb, _ in TOPICS:
        items = [p for p in pool if slug in p["topics"]]
        dated = [p for p in items if "date" in p]
        newest = ([p for p in dated if p["topics"][0] == slug] or dated)[:3]
        latest = "".join(f'<li><a href="{link("../", p["url"])}">{esc(p["title"])}</a></li>' for p in newest)
        url = link("../", f"topics/{slug}/")
        cards.append(f'<li class="card t-{slug}"><a class="art" href="{url}" tabindex="-1" aria-hidden="true">{cover(slug, slug)}</a>'
                     f'<div><h2><a href="{url}">{name}</a></h2><p>{blurb}</p><ul>{latest}</ul>'
                     f'<a class="all" href="{url}">All {len(items)} articles</a></div></li>')
        groups = [("Guides", "guides"), ("Leadership", "leadership"), ("Articles", "story")]
        body = "".join(f"<section><h2>{h}</h2>{rows([i for i in items if i['kind'] == k], '../../', True)}</section>"
                       for h, k in groups if any(i["kind"] == k for i in items))
        write(f"topics/{slug}/", f"{name} | AI Engineering Radar", blurb,
              f'<header class="head withcover"><div><nav class="crumbs" aria-label="Breadcrumb"><a href="../">Topics</a></nav>'
              f'<h1>{name}</h1><p class="standfirst">{blurb}</p><p class="meta">{len(items)} articles</p></div>{cover(slug, slug)}</header>'
              f'<div class="listing">{body}</div>', active="topics/", cls="index")
    write("topics/", "Topics | AI Engineering Radar", "Every article, grouped into eight parts of the AI engineering stack.",
          '<header class="head"><h1>Eight ways into AI engineering</h1><p class="standfirst">Every article sits under the part of the stack it is about, '
          'from the tools an agent calls to the way a team is run.</p></header>'
          f'<ul class="cards">{"".join(cards)}</ul>', active="topics/", cls="index")


# ---------------------------------------------------------------- the radar
def radar(items, latest, root, mini=False):
    """Direction is the topic, distance is the age. assets/radar.js uses the same inner and outer radii."""
    size, outer, inner = 640, 262, 52
    c, step = size / 2, 360 / len(TOPICS)

    def xy(r, deg):
        a = math.radians(deg - 90)
        return c + r * math.cos(a), c + r * math.sin(a)

    box = "54 54 532 532" if mini else f"0 0 {size} {size}"
    s = [f'<svg class="radar{" mini" if mini else ""}" viewBox="{box}" ' + ('aria-hidden="true">' if mini else 'role="group" aria-label="Radar of recent articles by topic">')]
    for week in range(RADAR_DAYS // 7, 0, -1):
        r = inner + week * 7 / RADAR_DAYS * (outer - inner)
        s.append(f'<circle class="ring w{week}" cx="{c}" cy="{c}" r="{r:.1f}"/>')
    # the beam is a fan of thin slices that fade out behind its leading edge
    slices = ""
    for k in range(14):
        (x1, y1), (x2, y2) = xy(outer, -4 * (k + 1)), xy(outer, -4 * k)
        slices += f'<path d="M{c} {c}L{x1:.1f} {y1:.1f}A{outer} {outer} 0 0 1 {x2:.1f} {y2:.1f}z" opacity="{.42 * (1 - k / 14) ** 1.6:.3f}"/>'
    s.append(f'<g class="beam">{slices}<path class="edge" d="M{c} {c}V{c - outer}"/></g>')
    for i in range(len(TOPICS)):
        (x1, y1), (x2, y2) = xy(inner, i * step), xy(outer, i * step)
        s.append(f'<line class="spoke" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>')
    if not mini:
        for i, (name, slug, _, _) in enumerate(TOPICS):
            a0, a1 = i * step + 1, (i + 1) * step - 1
            r = outer + 14
            if 90 < (a0 + a1) / 2 < 270:  # keep the lower labels the right way up
                r += 11
                (x1, y1), (x2, y2), sweep = xy(r, a1), xy(r, a0), 0
            else:
                (x1, y1), (x2, y2), sweep = xy(r, a0), xy(r, a1), 1
            s.append(f'<path id="arc{i}" d="M{x1:.1f} {y1:.1f}A{r} {r} 0 0 {sweep} {x2:.1f} {y2:.1f}" fill="none"/>'
                     f'<a href="{root}topics/{slug}/"><text class="sector"><textPath href="#arc{i}" startOffset="50%" text-anchor="middle">{name}</textPath></text></a>')
    perday, mid = (outer - inner) / RADAR_DAYS, 145
    placed = []
    for i, (_, slug, _, _) in enumerate(TOPICS):
        for it in [p for p in items if p["topics"][0] == slug]:
            age = (latest - it["date"]).days
            lo, hi = i * step + 6, (i + 1) * step - 6
            seed = int(hashlib.md5(it["url"].encode()).hexdigest(), 16) % 97 / 97
            best = None
            for n in range(60):  # try spots across the sector and keep the roomiest
                deg = lo + ((seed + n * 0.618) % 1) * (hi - lo)
                gap = min((math.hypot((age - q[0]) * perday, math.radians(deg - q[1]) * mid) for q in placed), default=99)
                if best is None or gap > best[0]:
                    best = (gap, deg)
                if gap > 18:
                    break
            deg = best[1]
            placed.append((age, deg))
            shown = age < RADAR_DAYS
            if mini and not shown:
                continue
            x, y = xy(inner + (min(age, RADAR_DAYS) + .5) * perday, deg)
            mark = '<circle class="m" r="5.8"/>' if it["kind"] == "story" else '<path class="m" d="M0-7.4 7.4 0 0 7.4-7.4 0z"/>'
            style = f'style="transform:translate({x:.1f}px,{y:.1f}px);--a:{deg:.1f}"'
            if mini:
                s.append(f'<g class="blip t-{slug}" {style}>{mark}</g>')
            else:
                s.append(f'<a class="blip t-{slug}{"" if shown else " off"}" {style} tabindex="-1" href="{link(root, it["url"])}" data-n="{age}" data-a="{deg:.1f}" '
                         f'data-s="{slug}" data-d="{short_day(it["date"])}" data-t="{esc(it["title"])}" aria-label="{esc(it["title"])}"><circle class="hit" r="11"/>{mark}</a>')
    s.append(f'<circle class="hub" cx="{c}" cy="{c}" r="{inner - 6}"/>')
    s.append(f'<text class="now" x="{c}" y="{c - 1}" text-anchor="middle">{latest.day}</text>'
             f'<text class="nowm" x="{c}" y="{c + 19}" text-anchor="middle">{latest.strftime("%b")}</text></svg>')
    return "".join(s)


def recent_items(pool, days):
    dated = [p for p in pool if "date" in p]
    latest = max((p["date"] for p in dated), default=None)
    return latest, sorted((p for p in dated if (latest - p["date"]).days < days), key=lambda p: p["date"], reverse=True)


COMMON = set("""a an and the of for to in on with by from as at is are now its it that this their into across via using than more agent agents ai google cloud
    code claude new data enterprise platform engineering production dec nov december november 2026 2025 can be has have or not over under gemini""".split())


def news_items(lessons):
    """News bullets from the leadership posts, oldest first, keeping only the first report of each story."""
    def names(body):  # product names and versions near the start, which identify a story
        return {w.lower() for w in re.findall(r"\b(?:[A-Z][\w.+-]{3,}|\d+\.\d+)", body[:110])} - COMMON

    every = [names(plain(x)) for p in lessons for x in re.findall(r"^[-*]\s+(.+)", dict(p["blocks"]).get("Also in the news", ""), re.M)]
    rare = {w for ws in every for w in ws if sum(w in o for o in every) <= 5}
    kept = []
    for p in reversed(lessons):
        text = dict(p["blocks"]).get("Also in the news", "")
        for raw in re.findall(r"^(?:[-*]|\d+[.)])\s+(.+(?:\n[ \t]+\S.*)*)", text, re.M):
            raw = re.sub(r"^\**(Other|Also)\**:?\**\s*", "", raw)
            body = plain(raw)
            if len(body) < 60 or re.match(r"(context|note|synthesis|optional)\b", body.lower()):
                continue
            words = set(re.findall(r"[a-z0-9][a-z0-9.%-]+", shorten(body, 260).lower())) - COMMON
            if any(len(words & k["words"]) >= max(4, .3 * min(len(words), len(k["words"]))) for k in kept):
                continue
            who = names(body)
            if any(who & k["names"] & rare and (p["date"] - k["date"]).days <= 7 or len(who & k["names"]) >= 3 for k in kept):
                continue
            lead = re.match(r"\*\*(.{12,110}?):?\*\*(\s*\([^)]*\))?\s*[:—–-]?\s*(?=\S)", raw)
            if lead and raw[lead.end():lead.end() + 1].isupper():
                title, rest = plain(lead[1]).rstrip(":. "), shorten(plain(raw[lead.end():]), 230)
            else:  # no headline of its own, so the first sentence stands in
                rest = shorten(body, 250)
                title = ""
            kept.append(dict(words=words, names=who, title=title, text=rest, date=p["date"], url=p["url"] + "#also-in-the-news"))
    return kept[::-1]


def headline(text):
    """A short line for the sidebar: the first clause, without a full stop."""
    text = re.split(r"(?<=[a-z0-9)])[.;]\s|\s\(|,\s|:\s", text)[0]
    return text.rstrip(".") if len(text) <= 110 else text[:105].rsplit(" ", 1)[0] + "…"


def build_new(lessons, stream):
    news = news_items(lessons)
    if not stream:
        return []
    latest = stream[0]["date"]
    fresh = [n for n in news if (latest - n["date"]).days < NEWS_DAYS]
    days = {}
    for n in fresh:
        days.setdefault(n["date"], []).append(n)
    left = ""
    for d, ns in days.items():
        lis = "".join(f'<li>{"<h3>" + esc(n["title"]) + "</h3>" if n["title"] else ""}<p>{esc(n["text"])}</p>'
                      f'<a class="more" href="{link("../", n["url"])}">Read more</a></li>' for n in ns)
        left += f'<section><h2><time datetime="{d.isoformat()}">{d.strftime("%A")}, {day(d)}</time></h2><ul class="news">{lis}</ul></section>'
    arts = "".join(f'<li>{swatch(p["topics"][0])}<a href="{link("../", p["url"])}">{esc(p["title"])}</a></li>' for p in stream[:10])
    write("new/", "New and latest | AI Engineering Radar", "Launches, releases and research in AI engineering from the last two weeks.",
          '<header class="head"><h1>New and latest</h1><p class="standfirst">Launches, releases and research from the last two weeks. '
          f'Each story appears once, on the day it was first picked up.</p><p class="meta">Updated {day(latest)}</p>'
          '<p class="also"><a href="../catch-up/">Catch up by topic</a> <a href="../weekly/">Weekly best</a></p></header>'
          f'<div class="stream"><div class="listing">{left or "<p>Nothing new in the last two weeks.</p>"}</div><aside class="side"><h2>Newest articles</h2><ul class="found">{arts}</ul>'
          f'<p class="allnew"><a class="all" href="../digest/">All articles</a></p></aside></div>', active="new/", cls="index")
    return fresh


def one_line(p):
    """The first sentence only, for places that need one line per article."""
    if p["kind"] != "story":
        return p["desc"]
    first = plain(p["blocks"][0][1].strip().split("\n\n")[0])
    m = re.match(r"(.{40,}?[a-z0-9)”%][.!?])(?=\s+[A-Z@“])", first)
    first = m[1] if m else first
    return (first if len(first) <= 175 else first[:165].rsplit(" ", 1)[0].rstrip(",;:—– ") + "…").rstrip(":")


def lines(items, root, attrs=None):
    return '<ul class="lines">' + "".join(
        f'<li data-u="{p["url"]}"{attrs(p) if attrs else ""}><a href="{link(root, p["url"])}">{esc(p["title"])}</a> <span>{esc(one_line(p))}</span></li>' for p in items) + "</ul>"


def build_catch_up(stream):
    """Every article from the last month on one page; site.js narrows it to the days asked for."""
    latest = stream[0]["date"]
    items = [p for p in stream if (latest - p["date"]).days < max(CATCH_UP)]
    groups = ""
    for name, slug, _, _ in TOPICS:
        mine = [p for p in items if p["topics"][0] == slug]
        if mine:
            groups += (f'<section class="t-{slug}"><h2>{swatch(slug)}{name} <span class="n">{len(mine)}</span></h2>' +
                       lines(mine, "../", lambda p: f' data-age="{(latest - p["date"]).days}"') + "</section>")
    pick = "".join(f'<button type="button" data-days="{n}" aria-pressed="{str(n == max(CATCH_UP)).lower()}">{n} days</button>' for n in CATCH_UP)
    write("catch-up/", "Catch up | AI Engineering Radar", "Every recent article in one line, grouped by topic.",
          '<header class="head"><h1>Catch up</h1><p class="standfirst">Everything you missed, one line each. Choose how far back to go.</p></header>'
          f'<div class="days-pick" role="group" aria-label="How far back">{pick}<label class="hide-read"><input type="checkbox" id="hideread"> Hide what I’ve read</label></div>'
          f'<p class="meta" id="upcount" role="status">{len(items)} articles up to {day(latest)}</p><div class="listing up">{groups}</div>', cls="index", active="new/")


def build_weekly(stream, lessons, news):
    """One page per week, Monday to Sunday. Picks come from content/weekly.json, or are chosen by topic and day."""
    path = CONTENT / "weekly.json"
    chosen = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    weeks = {}
    for p in stream:
        weeks.setdefault(p["date"] - dt.timedelta(days=p["date"].weekday()), []).append(p)
    newest, pages = max(weeks), []
    for monday, items in sorted(weeks.items(), reverse=True):
        if len(items) < 8 and monday != newest:
            continue
        picks = [p for t in chosen.get(monday.isoformat(), []) for p in items if p["title"].startswith(t)]
        for p in items:  # fill up to five, preferring topics and days not used yet
            if len(picks) >= 5:
                break
            if p not in picks and all(p["topics"][0] != q["topics"][0] and p["date"] != q["date"] for q in picks):
                picks.append(p)
        for p in items:
            if len(picks) >= 5:
                break
            if p not in picks:
                picks.append(p)
        pages.append(dict(monday=monday, items=items, picks=picks[:5], url=f"weekly/{monday.isoformat()}/"))
    for i, w in enumerate(pages):
        a, b = w["monday"], w["monday"] + dt.timedelta(days=6)
        w["name"] = f'{a.day}{"" if a.month == b.month else a.strftime(" %B")}{"" if a.year == b.year else a.strftime(" %Y")} to {day(b)}'
    for i, w in enumerate(pages):
        count = {}
        for p in w["items"]:
            count[p["topics"][0]] = count.get(p["topics"][0], 0) + 1
        top = max(count, key=count.get)
        rest = [p for p in w["items"] if p not in w["picks"]]
        told = [n for n in news if w["monday"] <= n["date"] < w["monday"] + dt.timedelta(days=7)][:5]
        brief = "".join(f'<li>{esc(shorten(n["title"] + ". " + n["text"] if n["title"] else n["text"], 180))}</li>' for n in told)
        other = "".join(f'<li><a href="../../{x["url"]}">{x["name"]}</a></li>' for x in pages if x is not w)
        write(w["url"], f'The best of {w["name"]} | AI Engineering Radar', f'Five articles worth your time from {w["name"]}.',
              f'<header class="head"><nav class="crumbs" aria-label="Breadcrumb"><a href="../">Weekly best</a></nav><h1>{w["name"]}</h1>'
              f'<p class="standfirst">Five worth your time out of {len(w["items"])}. The busiest topic was <a href="../../topics/{top}/">{TOPIC[top][0]}</a>, with {count[top]} articles.</p></header>'
              f'<div class="stream"><div>{posts(w["picks"], "../../")}</div><aside class="side">' +
              (f'<h2>Also happened</h2><ul class="lessons">{brief}</ul>' if brief else "") + (f'<h2>Other weeks</h2><ul class="lessons">{other}</ul>' if other else "") +
              f'</aside></div><section class="rest"><h2>The rest, in one line each</h2>{lines(rest, "../../")}</section>', cls="index", active="new/")
    cards = "".join(f'<section><h2><a href="../{w["url"]}">{w["name"]}</a></h2>{lines(w["picks"], "../")}<p><a class="all" href="../{w["url"]}">See the whole week</a></p></section>' for w in pages)
    write("weekly/", "Weekly best | AI Engineering Radar", "The five articles worth your time each week.",
          '<header class="head"><h1>Weekly best</h1><p class="standfirst">Short on time? Read five articles a week and stay current.</p></header>'
          f'<div class="listing">{cards}</div>', cls="index", active="new/")
    return pages


def build_saved():
    write("saved/", "Saved | AI Engineering Radar", "Your reading list.",
          '<header class="head"><h1>Saved for later</h1><p class="standfirst">Your reading list, kept in this browser.</p></header>'
          '<ul class="lines" id="saved"></ul><p id="nosaved">Nothing saved yet. Choose “Save” on any article and it will wait for you here.</p>',
          cls="index", head='<meta name="robots" content="noindex">')


def build_radar(pool):
    latest, items = recent_items(pool, RADAR_DAYS * 2 - 1)  # twice the window, so the replay starts full
    if not items:
        return
    now = [p for p in items if (latest - p["date"]).days < RADAR_DAYS]
    chips = "".join(f'<li><button type="button" class="t-{slug}" data-s="{slug}" aria-pressed="false">{swatch(slug)}{name} '
                    f'<span>{sum(p["topics"][0] == slug for p in now)}</span></button></li>' for name, slug, _, _ in TOPICS)
    newest = "".join(f'<li>{swatch(p["topics"][0])}<a href="{link("../", p["url"])}">{esc(p["title"])}</a></li>' for p in now[:6])
    write("radar/", "Radar | AI Engineering Radar", "Four weeks of AI engineering articles plotted by topic and age.",
          '<header class="head"><h1>What’s moving in AI engineering</h1><p class="standfirst">Every mark is an article. New ones appear at the centre and drift '
          'outward as they age, one ring a week, so a crowded middle means a topic is busy right now.</p></header>'
          f'<div class="scope" data-latest="{latest.isoformat()}" data-days="{RADAR_DAYS}"><div class="chart">{radar(items, latest, "../")}<div class="tip" hidden></div></div>'
          f'<div class="panel"><div class="replay"><button type="button" class="quiet" id="play">Replay four weeks</button>'
          f'<button type="button" class="quiet" id="sweep">Stop the sweep</button>'
          f'<label for="when">Showing <output id="date">{day(latest)}</output></label><input id="when" type="range" min="0" max="{RADAR_DAYS - 1}" value="{RADAR_DAYS - 1}"></div>'
          f'<h2>Topics</h2><ul class="chips">{chips}</ul><h2 id="listname">Newest articles</h2><ul class="found">{newest}</ul>'
          f'<p class="meta key"><i class="c"></i>Article <i class="d"></i>Leadership</p></div></div>', active="radar/", cls="index",
          head=f'<script src="../assets/radar.js?v={VER}" defer></script>')


def build_home(lessons, guides, stream, pool, fresh, weeks):
    """The blog: newest article first, PER_PAGE at a time, at / then page/2/, page/3/ and so on."""
    chunks = [stream[i:i + PER_PAGE] for i in range(0, len(stream), PER_PAGE)] or [[]]
    for n, chunk in enumerate(chunks, 1):
        path = "" if n == 1 else f"page/{n}/"
        root = "../" * path.count("/")
        side = "".join(f'<li><a href="{link(root, f"topics/{t[1]}/")}">{t[0]}</a> <span>{sum(t[1] in p["topics"] for p in pool)}</span></li>' for t in TOPICS)
        brief = "".join(f'<li><a href="{link(root, "new/")}">{esc(x["title"] or headline(x["text"]))}</a></li>' for x in fresh[:4])
        brief = f'<h2>In the news</h2><ul class="lessons">{brief}</ul><p class="allnew"><a class="all" href="{link(root, "new/")}">See what’s new</a></p>' if brief else ""
        aside = (f'<aside class="side">{brief}<h2>Topics</h2><ul class="lessons count">{side}</ul>'
                 f'<h2>Leadership</h2><ul class="lessons">' + "".join(f'<li><a href="{link(root, p["url"])}">{esc(p["title"])}</a></li>' for p in lessons[:5]) +
                 f'</ul><h2>Start with these</h2><ul class="lessons">' + "".join(f'<li><a href="{link(root, g["url"])}">{esc(g["title"])}</a></li>' for g in guides) + "</ul></aside>")
        latest, marks = recent_items(pool, RADAR_DAYS)
        chart = f'<a class="miniradar" href="{link(root, "radar/")}" aria-label="Open the radar">{radar(marks, latest, root, mini=True)}<span>Explore the radar</span></a>' if marks and n == 1 else ""
        stats = f'<p class="meta">{len(stream)} articles in {len(TOPICS)} topics. Last updated {day(latest)}.</p>' if marks else ""
        top = f'<header class="mast"><div><h1>{TAGLINE}</h1><p class="standfirst">{INTRO}</p>{stats}</div>{chart}</header>'
        if n == 1:
            known = json.dumps([p["url"] for p in stream[:80]], separators=(",", ":"))
            ups = "".join(f'<a href="catch-up/#{d}">{d} days</a>' for d in CATCH_UP)
            top += (f'<nav class="reader" aria-label="Catch up"><p class="since" id="since" hidden></p><div><b>Catch up on the last</b>{ups}</div>'
                    f'<div><a href="{weeks[0]["url"]}">This week’s best five</a></div></nav><script type="application/json" id="known">{known}</script>')
        if n == 1 and chunk:
            p, chunk = chunk[0], chunk[1:]
            u = link(root, p["url"])
            top += (f'<article class="feature" data-u="{p["url"]}"><a class="thumb" href="{u}" tabindex="-1" aria-hidden="true">{cover(p["topics"][0], p["url"])}</a>'
                    f'<div><h2><a href="{u}">{esc(p["title"])}</a></h2><p>{esc(p["desc"])}</p><a class="more" href="{u}">Read the full article</a><p class="meta">{meta_line(p)} '
                    f'<a href="{link(root, "topics/" + p["topics"][0] + "/")}">{TOPIC[p["topics"][0]][0]}</a></p></div></article>')
        elif n > 1:
            top = f'<header class="head"><h1>Older articles</h1><p class="meta">Page {n} of {len(chunks)}</p></header>'
        newer = f'<a rel="prev" href="{link(root, "" if n == 2 else f"page/{n - 1}/")}">Newer articles</a>' if n > 1 else "<span></span>"
        older = f'<a rel="next" href="{link(root, f"page/{n + 1}/")}">Older articles</a>' if n < len(chunks) else "<span></span>"
        body = f'{top}<div class="stream"><div>{posts(chunk, root)}<nav class="pages" aria-label="Pages">{newer}<span>Page {n} of {len(chunks)}</span>{older}</nav></div>{aside}</div>'
        write(path, "AI Engineering Radar" + (f", page {n}" if n > 1 else f": {TAGLINE[0].lower() + TAGLINE[1:]}"),
              INTRO, body, cls="home")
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
          '<header class="head"><h1>Find an article</h1><form class="bigfind" role="search"><input id="q" name="q" type="search" autofocus '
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
                                  f"<description>{esc(INTRO)}</description>{items}</channel></rss>", encoding="utf-8")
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
          '<header class="head"><h1>New here? Start with these</h1><p class="standfirst">Four short guides to the ideas the rest of the site builds on.</p></header>'
          f'<div class="listing">{rows(guides, "../", True)}</div>', active="guides/", cls="index")
    build_topics(pool)
    build_radar(pool)
    stream = sorted(articles + lessons, key=lambda p: p["date"], reverse=True)
    fresh = build_new(lessons, stream)
    build_catch_up(stream)
    weeks = build_weekly(stream, lessons, news_items(lessons))
    build_saved()
    build_home(lessons, guides, stream, pool, fresh, weeks)
    build_search(pool)
    paths = [("", ""), ("digest/", ""), ("leadership/", ""), ("topics/", ""), ("guides/", ""), ("radar/", ""), ("new/", ""), ("catch-up/", ""), ("weekly/", "")] + [(w["url"], "") for w in weeks]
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
