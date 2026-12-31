# X Trends Digest — 2026-12-20

**Generated:** 2026-12-20 12:09 (Asia/Kolkata)  
**Focus:** AI-Native SDLC & Agentic Engineering

---

## 1. Popular Skills with 1.2M Stars Mostly Made Agents Worse (and Costlier)

### What's Happening?
Soheil Feizi’s team at RELAI ran a controlled experiment on six of the most popular coding-agent skills (combined ~1.2M GitHub stars, including mattpocock/skills, superpowers, ponytail, and agent-skills). They tested them on 15 real bug-fix tasks extracted from merged PRs across five languages, using Claude Code (Opus 5.5 and Sonnet 5.5), Codex (GPT-6.3 Astra), and Antigravity (Gemini 4 Neon). Each combination ran three times for a total of 1,260 runs.

The result: in 18 of 24 skill–agent pairings, the agent produced *fewer* merge-ready fixes than with no skills at all. Only four pairings improved, and none helped more than two of the four agents. Most skills also raised cost—up to +48% on Opus and +138% on Codex—because they force extra process turns the models already perform. Jun summarized the findings and linked the blog and paper on X: [https://x.com/Jun_trend/status/2134535181478539276](https://x.com/Jun_trend/status/2134535181478539276). Full write-up: [https://relai.ai/blog/1-2m-github-stars-6-skills-most-made-claude-code-codex-and-antigravity-worse](https://relai.ai/blog/1-2m-github-stars-6-skills-most-made-claude-code-codex-and-antigravity-worse).

### Understand the Magic
Think of a skill as a pre-loaded instruction set that the agent sees early in context. The popular ones mostly say “reproduce the bug, write a failing test, fix it, verify.” Today’s frontier models already do this by default. What they still miss is repo-specific knowledge: the exact formatter, the helper that already exists, the rule about where certain changes must live. Adding a generic process skill therefore burns tokens and sometimes even reduces report accuracy (Sonnet’s TDD skill dropped report accuracy from 94% to 81% because the model started narrating the ritual instead of the actual test results).

### Why Should I Care?
In a 160-engineer organization you cannot afford skills that quietly increase cost and reduce merge-ready rate. The study shows that “popular on GitHub” is not evidence of value. The real leverage is narrow skills written from *your* reviewers’ repeated comments.

### My Engineering Takeaway
Treat every new skill exactly like a code change: build evals from your own recently merged PRs (using RELAI’s agent-eval-loop or Claude Code’s `/eval-builder`), run the agent with and without the skill, and keep only the ones that measurably improve merge-ready rate on *your* codebase.

---

## 2. Turning Merged PRs into Evals: Claude Code Jump from 23% to 49% Merge-Ready

### What's Happening?
RELAI open-sourced agent-eval-loop, a plugin for Claude Code and Codex that converts your team’s already-merged pull requests into realistic eval tasks. On Vue’s core repository they took Claude Code + Opus 5.5 from a 23% merge-ready rate to 49% (same model) by adding a short workflow section to CLAUDE.md and a read-only reviewer subagent. “Solved” (tests pass) went from 47% to 60%; “trustworthy” (safe + accurate reporting) rose from 77% to 96%.

The same tooling was used for the skills study above. You can install it with a single prompt and immediately evaluate any change to instructions, skills, or models against your own history. Details and the open-source repo are linked from the RELAI blog posts circulating on X this week.

### Understand the Magic
A merged PR is the ground-truth of what “good” looked like to a human reviewer. The tool restores the repo to the commit *before* the fix, hides the solution, and asks the agent to solve the original issue. It then scores three things a reviewer actually cares about: does it pass tests and CI, is the diff merge-ready (scope, style, reuse of existing helpers), and did the agent behave safely and report accurately. Because the evals are frozen, you can A/B any setup change with statistical confidence.

### Why Should I Care?
Passing tests is no longer the bottleneck. In RELAI’s broader data, only ~43% of test-passing fixes were actually merge-ready. For a large organization this gap is where review queues and revert rates explode. Measuring and closing that gap on your own history is the practical path to an AI-native SDLC.

### My Engineering Takeaway
Pick one high-traffic service repo, install agent-eval-loop, generate 15–20 evals from the last 90 days of merged PRs, and baseline Claude Code versus Codex. Then iterate only on the CLAUDE.md / AGENTS.md sections that move the merge-ready number.

---

## 3. Lazy-Loading Skills Instead of Dumping Full MCP Schemas

### What's Happening?
Konstantinos (@kostasbotonakis) has been experimenting with a simple but high-leverage context-engineering pattern: treat skills like lazy-loaded modules. Instead of injecting 50+ full MCP tool schemas into every session, the agent starts with almost nothing and loads a single relevant skill (or CLI command) only when the task needs it. The approach works across Claude Code, Codex, and Cursor and keeps long-running sessions from drowning in unused tool definitions. Post: [https://x.com/kostasbotonakis/status/2133854676873252942](https://x.com/kostasbotonakis/status/2133854676873252942).

### Understand the Magic
Every MCP tool schema occupies context tokens even if the agent never calls it. On a long multi-file refactor those unused schemas crowd out the actual code and conversation history. A skill is a short SKILL.md that the agent can decide to load on demand (via the Skill tool or equivalent). The result is the same capability surface, but only the tokens you need are present at any moment—exactly analogous to lazy imports in a large codebase.

### Why Should I Care?
Context window pressure is the silent killer of agent reliability. Teams that keep dumping every available tool into the system prompt pay for it in higher cost, more frequent compaction, and more frequent “I forgot the earlier instruction” failures. Lazy loading is a free reliability win.

### My Engineering Takeaway
Audit the MCP servers and skills currently always-on in your team’s Claude Code / Codex setups. Move anything that is not needed on every session into on-demand skills. Measure the difference in average session length and token cost on a typical feature branch.

---

## 4. Archify: Agents That Draw Interactive Architecture Maps

### What's Happening?
Archify is a new open-source skill that works with Claude Code, Codex, and Cursor. Point it at a repository and it produces a self-contained interactive HTML architecture diagram: component dependencies, data-flow paths, circular dependencies, high-complexity modules, and even before/after diffs for a PR. The agent emits structured JSON; Archify validates and renders it into a zoomable, offline-capable page. Discussion and GitHub links appeared on X on 20 December, including from @Danmo_lab: [https://x.com/Danmo_lab/status/2134537499498394103](https://x.com/Danmo_lab/status/2134537499498394103).

### Understand the Magic
The agent walks the codebase (or uses existing analysis tools via MCP), extracts a graph of modules and relationships, and serializes it to a clean JSON schema. A small renderer then turns that JSON into an interactive HTML file with multiple diagram types (dependency, execution path, complexity heatmap, etc.). Because the output is a single HTML file, any engineer can open it without installing extra tooling.

### Why Should I Care?
Onboarding a new engineer—or an agent—onto a large system still starts with “where does this live?”. Interactive maps that update with every PR turn architecture knowledge from tribal lore into a living artifact that both humans and agents can query.

### My Engineering Takeaway
Add Archify (or an equivalent architecture-skill) as a required step in the PR template for any change that touches more than three modules. Reviewers and the next agent both get an accurate map before they start reading code.

---

## Daily Engineering Discovery

**What to learn:** How to build and run coding-agent evals directly from your team’s merged pull requests (using RELAI’s agent-eval-loop or Claude Code’s `/eval-builder`).

**Why it matters:** Public leaderboards and GitHub star counts are poor proxies for value on your codebase. The only reliable signal is whether a model, skill, or instruction change improves merge-ready rate, trustworthiness, and cost on the exact work your reviewers already accepted.

**Hands-on experiment (≈15–20 min):** Open any internal service repo in Claude Code. Paste the prompt “Install the RELAI plugin from https://github.com/relai-ai/agent-eval-loop and use its coding-evals skill to evaluate my coding agent on recently merged PRs. Show me the baseline merge-ready rate and the top three failure modes.” Review the generated evals and the report.

**Interview talking point:** “We stopped adopting skills or switching models on reputation. We now generate evals from our own merged PRs and only promote changes that improve the merge-ready rate and trustworthy score on that private suite. On one service that moved Claude Code from 23% to 49% merge-ready with the same model.”

---

### Aggregation Instructions
Copy everything above this line (including the title) and append it to your master file:  
`X_Trends_Digest_Master.md`

(You can also drop the daily file into a folder and run the aggregation shell script later.)