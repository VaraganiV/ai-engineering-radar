#!/usr/bin/env python3
"""Build the AI Engineering Radar site from Markdown files.

Input : content/<section>/DDMMYY-Title.md
Output: _site/<section>/<yyyy-mm-dd-title>/index.html  (one page per file)
        _site/<section>/index.html                     (listing, newest first)
Run   : python build.py
"""
import datetime as dt
import html
import re
import shutil
from pathlib import Path

import markdown

ROOT = Path(__file__).parent
CONTENT = ROOT / "content"
OUT = ROOT / "_site"
TEMPLATE = (ROOT / "templates" / "page.html").read_text(encoding="utf-8")

# Add a new section by adding a folder under content/ and an entry here.
SECTIONS = {
    "digest": (
        "X Trends Digest",
        "Daily picks from X on AI-native SDLC and agentic engineering: what happened, how it works, what to try.",
    ),
    "leadership": (
        "AI-Native Engineering Leadership",
        "Daily lessons with a hands-on assignment and an interview challenge.",
    ),
}

NAME_RE = re.compile(r"^(\d{2})(\d{2})(\d{2})-(.+)\.md$")
RENDER_TAG_RE = re.compile(r"<grok:render.*?</grok:render>", re.DOTALL)
AGG_RE = re.compile(r"\n-{3,}\s*\n+#{2,3}\s*Aggregation Instructions.*\Z", re.DOTALL)
H1_RE = re.compile(r"\A\s*#\s+.*\n")
MERMAID_RE = re.compile(
    r'<pre><code class="language-mermaid">(.*?)</code></pre>', re.DOTALL
)


def slugify(text):
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text[:70].strip("-")


def parse_name(path):
    m = NAME_RE.match(path.name)
    if not m:
        return None
    dd, mm, yy, title = m.groups()
    try:
        date = dt.date(2000 + int(yy), int(mm), int(dd))
    except ValueError:
        return None
    return date, title.replace("_", " ").strip()


def clean(md_text):
    md_text = RENDER_TAG_RE.sub("", md_text)  # Grok citation placeholders
    md_text = AGG_RE.sub("\n", md_text)  # the "append to master file" footer
    md_text = H1_RE.sub("", md_text, count=1)  # page title is shown separately
    return md_text.strip() + "\n"


def to_html(md_text):
    body = markdown.markdown(
        md_text,
        extensions=["fenced_code", "tables", "sane_lists", "nl2br"],
        output_format="html5",
    )
    has_mermaid = bool(MERMAID_RE.search(body))
    body = MERMAID_RE.sub(r'<pre class="mermaid">\1</pre>', body)
    return body, has_mermaid


def reading_minutes(md_text):
    return max(1, round(len(md_text.split()) / 220))


def render(title, root, body, extra_head="", extra_foot=""):
    return (
        TEMPLATE.replace("{{TITLE}}", html.escape(title))
        .replace("{{ROOT}}", root)
        .replace("{{HEAD}}", extra_head)
        .replace("{{BODY}}", body)
        .replace("{{FOOT}}", extra_foot)
    )


MERMAID_JS = (
    '<script type="module">import mermaid from '
    '"https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";'
    "mermaid.initialize({startOnLoad:true,theme:matchMedia("
    "'(prefers-color-scheme: dark)').matches?'dark':'default'});</script>"
)

SEARCH_JS = """<script>
const q=document.getElementById('q');
if(q){q.addEventListener('input',()=>{const v=q.value.toLowerCase();
document.querySelectorAll('.entries li').forEach(li=>{li.hidden=!li.textContent.toLowerCase().includes(v)});
document.querySelectorAll('.month').forEach(m=>{const ul=m.nextElementSibling;
m.hidden=![...ul.children].some(li=>!li.hidden)});});}
</script>"""


def collect():
    data = {}
    for key in SECTIONS:
        items = []
        for path in sorted((CONTENT / key).glob("*.md")):
            parsed = parse_name(path)
            if not parsed:
                print(f"  skip (name must be DDMMYY-Title.md): {path.name}")
                continue
            date, title = parsed
            raw = path.read_text(encoding="utf-8")
            md_text = clean(raw)
            items.append(
                {
                    "date": date,
                    "title": title,
                    "slug": f"{date.isoformat()}-{slugify(title)}",
                    "md": md_text,
                }
            )
        items.sort(key=lambda i: (i["date"], i["title"]), reverse=True)
        # make slugs unique if two files share a date and title
        seen = {}
        for it in items:
            n = seen.get(it["slug"], 0)
            seen[it["slug"]] = n + 1
            if n:
                it["slug"] += f"-{n + 1}"
        data[key] = items
    return data


def build_article(key, items, idx):
    it = items[idx]
    label = SECTIONS[key][0]
    body, has_mermaid = to_html(it["md"])
    newer = items[idx - 1] if idx > 0 else None
    older = items[idx + 1] if idx + 1 < len(items) else None
    nav = '<nav class="pager">'
    nav += (
        f'<a href="../{older["slug"]}/">&larr; {html.escape(older["title"])}</a>'
        if older
        else "<span></span>"
    )
    nav += (
        f'<a href="../{newer["slug"]}/">{html.escape(newer["title"])} &rarr;</a>'
        if newer
        else "<span></span>"
    )
    nav += "</nav>"
    page = (
        f'<p class="crumbs"><a href="../../">Home</a> / <a href="../">{html.escape(label)}</a></p>'
        f'<article><p class="eyebrow">{it["date"].strftime("%d %b %Y")} · '
        f'{reading_minutes(it["md"])} min read</p>'
        f'<h1>{html.escape(it["title"])}</h1>{body}</article>{nav}'
    )
    out = OUT / key / it["slug"] / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        render(f'{it["title"]} · {label}', "../../", page,
               extra_foot=MERMAID_JS if has_mermaid else ""),
        encoding="utf-8",
    )


def build_listing(key, items):
    label, blurb = SECTIONS[key]
    parts = [
        '<p class="crumbs"><a href="../">Home</a></p>',
        f"<h1>{html.escape(label)}</h1>",
        f'<p class="lead">{html.escape(blurb)}</p>',
        f'<p class="count">{len(items)} entries</p>',
        '<input id="q" type="search" placeholder="Search titles..." aria-label="Search">',
        '<div class="entries">',
    ]
    month = None
    open_ul = False
    for it in items:
        m = it["date"].strftime("%B %Y")
        if m != month:
            if open_ul:
                parts.append("</ul>")
            parts.append(f'<h2 class="month">{m}</h2><ul>')
            month, open_ul = m, True
        parts.append(
            f'<li><time>{it["date"].strftime("%d %b")}</time>'
            f'<a href="{it["slug"]}/">{html.escape(it["title"])}</a></li>'
        )
    if open_ul:
        parts.append("</ul>")
    parts.append("</div>")
    out = OUT / key / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        render(label, "../", "\n".join(parts), extra_foot=SEARCH_JS),
        encoding="utf-8",
    )


def build_home(data):
    """Use the existing root index.html if present; otherwise generate a simple one."""
    existing = ROOT / "index.html"
    if existing.exists():
        shutil.copy(existing, OUT / "index.html")
        return
    cards = []
    for key, (label, blurb) in SECTIONS.items():
        items = data[key]
        latest = items[0]["date"].strftime("%d %b %Y") if items else "-"
        cards.append(
            f'<a class="card" href="{key}/"><h2>{html.escape(label)}</h2>'
            f"<p>{html.escape(blurb)}</p>"
            f"<small>{len(items)} entries · latest {latest}</small></a>"
        )
    body = "<h1>AI Engineering Radar</h1><p class='lead'>Short, practical reads on AI-native engineering.</p>" + "".join(cards)
    (OUT / "index.html").write_text(render("AI Engineering Radar", "", body), encoding="utf-8")


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "assets").mkdir(parents=True)
    shutil.copy(ROOT / "templates" / "style.css", OUT / "assets" / "style.css")
    (OUT / ".nojekyll").write_text("")
    data = collect()
    total = 0
    for key, items in data.items():
        for i in range(len(items)):
            build_article(key, items, i)
        build_listing(key, items)
        total += len(items)
        print(f"{key}: {len(items)} pages")
    build_home(data)
    print(f"Done: {total} pages -> {OUT}")


if __name__ == "__main__":
    main()
