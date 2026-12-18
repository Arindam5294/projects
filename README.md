# Swanix · Daily Builder Portfolio

One original tool a day. Built, tested, documented, published. Quality over quantity.

> ✅ Active streak — every build passes a quality gate before it ships:
> runs, tests pass, README with problem + demo + how-to-run, no secrets, MIT license.

## Gallery

| Date | Project | Pitch | Stack | Demo | Status |
|---|---|---|---|---|---|
| 2026-12-09 | [KrishiTranslate](projects/2026-12-09-krishi-translate) | Farmer advisories → Hindi / regional-language PDF handouts | Python · Streamlit · Gemini | [Preview](projects/2026-12-09-krishi-translate/preview.html) | ✅ live |
| 2026-12-18 | [SinchaiPlan](projects/2026-12-18-sinchai-plan) | When to irrigate, how much, how long to run the pump: FAO-56 scheduler for 12 Indian crops with a free 16-day forecast | Python (stdlib) · JS web app | [Web app](projects/2026-12-18-sinchai-plan/index.html) · [Demo output](projects/2026-12-18-sinchai-plan/demo.txt) | ✅ 16 tests pass |
<!-- gallery:end -->

![SinchaiPlan](projects/2026-12-18-sinchai-plan/screenshot.png)

![KrishiTranslate](projects/2026-12-09-krishi-translate/screenshot.png)

## How the daily build runs
- **Every day at 06:00 IST** GitHub Actions runs [`daily-agri-build.yml`](.github/workflows/daily-agri-build.yml), which runs [`builder/daily_build.py`](builder/daily_build.py).
- It takes the next idea from the agriculture queue in [`ideas.md`](ideas.md) and builds a stdlib-only Python tool with tests, a README and a demo. It uses free AI only: GitHub Models through the workflow's own token, then free Gemini, Groq or OpenRouter tiers if their key is saved as a secret in this repo.
- **Quality gate:** tests pass (6 or more), `--help` and an offline demo run, stdlib-only imports, no secrets. A failed build gets up to 2 AI repair rounds. Nothing is published unless every check passes.
- One project a day. If today's folder already exists, the run does nothing. To refill the queue, add lines to `ideas.md`.

## Rotation themes
- 🌾 Agri-tech (daily focus): irrigation, crop, soil & water conservation, farm machinery, post-harvest, tools for Indian farmers
- 🤖 AI agents & dev tools
- ₿ Crypto & Bitcoin ordinals data
- 🎓 Utilities for Indian students & creators

## Rules for myself
- No todo apps / weather clones / basic calculators.
- Never push broken or half-done work.
- No fake activity, no spam commits, credit any borrowed code.
- Every project gets a README, tests, license and a screenshot/gif.
