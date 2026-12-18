# Daily Builder skill (standing job)

> **Automated since 2026-12-18.** Daily focus: **agriculture**. `.github/workflows/daily-agri-build.yml`
> runs every day at 06:00 IST, takes the next idea from the queue in `ideas.md`, builds it with
> `builder/daily_build.py` (free GitHub Models via the workflow token; Gemini only if a key exists),
> and commits it only if the quality gate passes. Before this, the job only ran when Swanix typed
> "build today" in chat, which is why it stopped after 2026-12-09. Keep the queue in `ideas.md` stocked.

**Repeats every day at 10:00 IST when triggered** (no persistent scheduler on this platform; " runs when Swanix says "build today").

## Setup (done)
- Public repo `Arindam5294/projects`, gallery README.
- Profile README in `Arindam5294/Arindam5294` upgraded.
- Each project: `projects/YYYY-MM-DD-short-name/` with README, code, tests, screenshot/gif.

## Daily loop
1. **Idea** — list 3, check GitHub for copies, pick one with a real user + wow factor. Log in `ideas.md`.
2. **Build** — small scope, finish in one session, type hints, error handling.
3. **Quality gate** (all must pass or don't publish):
   - runs; tests pass; lint clean
   - README: problem, demo, run in <3 commands, how it works
   - live demo when possible (GitHub Pages / Streamlit / HF Space)
   - no secrets, no junk, MIT license
4. **Publish** — commit, update gallery table.
5. **Report** — 3 lines to Swanix.

## Weekly flagship (Sunday)
- Move best project to its own repo, polish: UI, real data, CI badge, live demo, architecture diagram, demo-video script.
- Pin top 6 on profile. Write a 5-line LinkedIn post draft (Swanix posts it).

## Rules
- Never touch Unravix Lens. Ask before anything that costs money.
- Never fake activity or spam commits. Credit borrowed code.
