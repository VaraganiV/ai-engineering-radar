# AI Engineering Radar

A static site built from Markdown and published at https://varaganiv.github.io/ai-engineering-radar/

## Add content

Name files `DDMMYY-Title.md` and put them in `content/digest/` or `content/leadership/`, then push.
Or let the script sort, commit and push them:

    python3 publish.py --from-downloads

Evergreen guides go in `content/guides/`, named `5-some-title.md`. The number sets the order.

## Preview on your computer

    python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
    .venv/bin/python build.py --serve

## Change things

- Leadership headlines and summaries: `content/titles.json`
- The five picks for a week: `content/weekly.json`, listed by the Monday (chosen automatically if a week is missing)
- Topics, section descriptions and settings: the top of `build.py`
- Colours and type: `assets/style.css`
- Cover art: `covers.py`
- Header and footer: `templates/base.html`

Never edit `_site/`. It is rebuilt every time.
