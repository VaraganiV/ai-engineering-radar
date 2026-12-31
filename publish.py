#!/usr/bin/env python3
"""One-command publish: inbox folder -> repo content folders -> git push.

Usage (from anywhere):
    python3 ~/Workstation/ai-engineering-radar/publish.py
    python3 publish.py --dry-run        # show what would happen, change nothing
    python3 publish.py --no-push        # copy + commit, but don't push
    python3 publish.py --from-downloads # first pull DDMMYY-*.md files out of ~/Downloads

Flow:
    ~/Downloads (optional)  ->  ~/Workstation/GrokSource (inbox)
    inbox  ->  repo/content/digest or repo/content/leadership  (detected from file content)
    git pull --rebase, git add, git commit, git push
    processed files move to inbox/_published/ so nothing is handled twice
"""
import argparse
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HOME = Path.home()
DEFAULT_INBOX = HOME / "Workstation" / "GrokSource"
DEFAULT_REPO = HOME / "Workstation" / "ai-engineering-radar"
DOWNLOADS = HOME / "Downloads"
NAME_RE = re.compile(r"^\d{6}-.+\.md$")  # DDMMYY-Title.md


def classify(text):
    """Return the section a file belongs to, or None if unsure."""
    if "X_Trends_Digest_Master" in text:
        return "digest"
    if "AI_Native_Engineering_Leadership_Master" in text:
        return "leadership"
    head = text[:400].lower()
    if "x trends digest" in head:
        return "digest"
    if "engineering leadership" in head:
        return "leadership"
    return None


def git(repo, *args, check=True):
    return subprocess.run(["git", "-C", str(repo), *args], check=check,
                          capture_output=True, text=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inbox", type=Path, default=DEFAULT_INBOX)
    ap.add_argument("--repo", type=Path, default=DEFAULT_REPO)
    ap.add_argument("--from-downloads", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-push", action="store_true")
    a = ap.parse_args()

    inbox, repo = a.inbox.expanduser(), a.repo.expanduser()
    if not (repo / ".git").exists():
        sys.exit(f"Not a git repo: {repo}")
    inbox.mkdir(parents=True, exist_ok=True)

    if a.from_downloads and DOWNLOADS.exists():
        n = 0
        for f in sorted(DOWNLOADS.glob("*.md")):
            if NAME_RE.match(f.name):
                print(f"  downloads -> inbox: {f.name}")
                if not a.dry_run:
                    shutil.move(str(f), str(inbox / f.name))
                n += 1
        print(f"Pulled {n} file(s) from Downloads")

    files = sorted(f for f in inbox.glob("*.md") if NAME_RE.match(f.name)) if not a.dry_run \
        else sorted(list(inbox.glob("*.md")) + (
            [f for f in DOWNLOADS.glob("*.md") if NAME_RE.match(f.name)] if a.from_downloads else []))
    if not files:
        print(f"Nothing to publish in {inbox}")
        return

    if not a.dry_run:
        r = git(repo, "pull", "--rebase", "--autostash", check=False)
        if r.returncode != 0 and "no tracking information" not in r.stderr:
            sys.exit("git pull failed:\n" + r.stderr)

    counts = {"digest": 0, "leadership": 0}
    unsorted, copied, skipped = [], [], 0
    for f in files:
        if not NAME_RE.match(f.name):
            continue
        section = classify(f.read_text(encoding="utf-8", errors="replace"))
        if not section:
            unsorted.append(f.name)
            continue
        dest = repo / "content" / section / f.name
        if dest.exists() and dest.read_bytes() == f.read_bytes():
            skipped += 1
        else:
            counts[section] += 1
            copied.append(f"{section}/{f.name}")
            if not a.dry_run:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest)
        if not a.dry_run:
            done = inbox / "_published"
            done.mkdir(exist_ok=True)
            shutil.move(str(f), str(done / f.name))

    print(f"digest: {counts['digest']} new | leadership: {counts['leadership']} new | "
          f"unchanged: {skipped} | unsorted: {len(unsorted)}")
    for n in unsorted:
        print(f"  could not tell which section: {n} (left in inbox)")
    if a.dry_run:
        for c in copied:
            print("  would add", c)
        return

    git(repo, "add", "content")
    if not git(repo, "status", "--porcelain", "content").stdout.strip():
        print("Repo already up to date, nothing to commit.")
        return
    msg = (f"Add content {datetime.now():%Y-%m-%d}: "
           f"{counts['digest']} digest, {counts['leadership']} leadership")
    git(repo, "commit", "-m", msg)
    print("Committed:", msg)
    if a.no_push:
        print("Skipped push (--no-push).")
        return
    r = git(repo, "push", check=False)
    if r.returncode != 0:
        sys.exit("git push failed:\n" + r.stderr)
    print("Pushed. The site rebuilds in ~1 minute.")


if __name__ == "__main__":
    main()
