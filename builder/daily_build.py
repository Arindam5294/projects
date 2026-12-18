#!/usr/bin/env python3
"""Daily agri builder: builds ONE original agriculture tool per day into projects/YYYY-MM-DD-<slug>/.

Runs unattended in GitHub Actions (.github/workflows/daily-agri-build.yml) with free AI only:
GitHub Models through the workflow's own GITHUB_TOKEN (permission `models: read`, no secret needed),
falling back to Gemini's free tier only if a GEMINI_API_KEY secret happens to exist.

Pipeline: pick the next idea in ideas.md -> write module (stdlib-only Python CLI) -> write tests ->
quality gate (pytest, --help, offline demo, stdlib-only imports, no secrets) with up to 2 AI repair
rounds -> README -> copy into projects/, add a gallery row, tick the idea. Nothing is published
unless every gate passes. If an idea fails, it is marked [!] and the next idea is tried (max 2 per day).

Usage: python builder/daily_build.py [--dry-run] [--idea SLUG] [--date YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = ROOT / "projects"
IDEAS = ROOT / "ideas.md"
README = ROOT / "README.md"
GALLERY_END = "<!-- gallery:end -->"
# (endpoint, model) pairs, all free with the workflow's GITHUB_TOKEN (permission models: read)
MODELS = [("https://models.github.ai/inference/chat/completions", "openai/gpt-4.1"),
          ("https://models.github.ai/inference/chat/completions", "openai/gpt-4o"),
          ("https://models.inference.ai.azure.com/chat/completions", "gpt-4o"),
          ("https://models.github.ai/inference/chat/completions", "openai/gpt-4.1-mini")]
IDEA_RE = re.compile(r"^- \[ \] `([a-z0-9-]+)` — \*\*(.+?)\*\* — (.+)$")

SYSTEM = (
    "You are a senior Python engineer who is also an Indian agricultural engineer (B.Tech Agri Engg, "
    "GATE AG level). You build small, correct, genuinely useful tools for Indian farmers, extension "
    "officers, FPOs, agri-entrepreneurs and Agri Engg students. You use standard published methods "
    "(FAO, ICAR, BIS, ASABE, CACP, RBI/NABARD, KVIC, NRCS) and never invent statistics: when a value "
    "is a typical/default figure, say so in a comment and let the user override it with a CLI flag. "
    "Output only what is asked, in fenced code blocks."
)


# ----------------------------------------------------------------------------- AI (free tiers)
class AIUnavailable(RuntimeError):
    """No free model answered at all: an infrastructure problem, not the idea's fault."""


def _post(url: str, body: dict, headers: dict, timeout: int = 240) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          "User-Agent": "swanix-daily-builder", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise RuntimeError(f"non-JSON reply ({len(raw)} bytes): {raw[:120]!r}")


def ask(prompt: str, max_tokens: int = 4000) -> str:
    """Try GitHub Models (free with GITHUB_TOKEN), then Gemini free tier if a key exists."""
    errors = []
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_MODELS_TOKEN")
    hdr = {"Authorization": f"Bearer {tok}"} if tok else {}
    for url, model in MODELS:
        for attempt in range(2):
            try:
                d = _post(url,
                          {"model": model, "temperature": 0.3, "max_tokens": max_tokens,
                           "messages": [{"role": "system", "content": SYSTEM},
                                        {"role": "user", "content": prompt}]}, hdr)
                ch = d["choices"][0]
                if ch.get("finish_reason") == "length":
                    errors.append(f"{model}: truncated"); break
                print(f"  ai: {model}", flush=True)
                return ch["message"]["content"]
            except urllib.error.HTTPError as e:
                errors.append(f"{model}: HTTP {e.code}")
                if e.code == 429 and attempt == 0:
                    time.sleep(30); continue
                break
            except Exception as e:  # network hiccup / odd reply
                errors.append(f"{model}: {type(e).__name__} {str(e)[:160]}"); break
    for env, url, model in (("GROQ_API_KEY", "https://api.groq.com/openai/v1/chat/completions",
                             "llama-3.3-70b-versatile"),
                            ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1/chat/completions",
                             "deepseek/deepseek-chat-v3-0324:free")):
        if not os.environ.get(env):
            continue
        try:
            d = _post(url, {"model": model, "temperature": 0.3, "max_tokens": 8000,
                            "messages": [{"role": "system", "content": SYSTEM},
                                         {"role": "user", "content": prompt}]},
                      {"Authorization": f"Bearer {os.environ[env]}"})
            ch = d["choices"][0]
            if ch.get("finish_reason") != "length":
                print(f"  ai: {model}", flush=True)
                return ch["message"]["content"]
            errors.append(f"{model}: truncated")
        except Exception as e:
            errors.append(f"{model}: {type(e).__name__}")
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
            try:
                d = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                          {"systemInstruction": {"parts": [{"text": SYSTEM}]},
                           "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                           "generationConfig": {"maxOutputTokens": 16000, "temperature": 0.3}},
                          {"x-goog-api-key": key})
                c = d["candidates"][0]
                if c.get("finishReason") == "MAX_TOKENS":
                    errors.append(f"{model}: truncated"); continue
                print(f"  ai: {model}", flush=True)
                return "".join(p.get("text", "") for p in c["content"]["parts"] if not p.get("thought"))
            except Exception as e:
                errors.append(f"{model}: {type(e).__name__}")
    raise AIUnavailable("no free AI model answered: " + "; ".join(errors))


def fence(text: str, label: str | None = None) -> str:
    """Return the body of the (first / labelled) fenced code block."""
    blocks = re.findall(r"```([^\n]*)\n(.*?)```", text, re.S)
    if label:
        for info, body in blocks:
            if label in info:
                return body.strip() + "\n"
        return ""
    if blocks:
        return max(blocks, key=lambda b: len(b[1]))[1].strip() + "\n"
    return text.strip() + "\n"


# ----------------------------------------------------------------------------- ideas & repo
def existing_slugs() -> set[str]:
    return {re.sub(r"^\d{4}-\d{2}-\d{2}-", "", p.name) for p in PROJECTS.iterdir() if p.is_dir()}


def queue(only: str | None = None) -> list[tuple[str, str, str]]:
    have = existing_slugs()
    out = []
    for line in IDEAS.read_text(encoding="utf-8").splitlines():
        m = IDEA_RE.match(line.strip())
        if m and m.group(1) not in have and (not only or m.group(1) == only):
            out.append(m.groups())
    return out


def mark_idea(slug: str, mark: str, note: str) -> None:
    lines = IDEAS.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith(f"- [ ] `{slug}`"):
            lines[i] = line.replace("- [ ]", f"- [{mark}]", 1) + f" {note}"
    IDEAS.write_text("\n".join(lines) + "\n", encoding="utf-8")


def add_gallery_row(row: str) -> None:
    text = README.read_text(encoding="utf-8")
    if GALLERY_END not in text:
        raise RuntimeError(f"README.md has no {GALLERY_END} marker")
    README.write_text(text.replace(GALLERY_END, row + "\n" + GALLERY_END, 1), encoding="utf-8")


# ----------------------------------------------------------------------------- quality gate
SECRET_RE = re.compile(r"(ghp_[A-Za-z0-9]{20,}|github_pat_|AIza[0-9A-Za-z_-]{30,}|sk-[A-Za-z0-9]{20,}|"
                       r"xox[bp]-|-----BEGIN [A-Z ]*PRIVATE KEY)")


def run(cmd: list[str], cwd: Path, timeout: int = 120) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "GITHUB_TOKEN": "",
                                "GEMINI_API_KEY": ""})
        return p.returncode, (p.stdout + p.stderr)
    except subprocess.TimeoutExpired:
        return 124, "timed out"


def gate_code(work: Path, mod: str) -> list[str]:
    """Static + runtime checks on the module and tests. Returns a list of problems (empty = pass)."""
    probs = []
    src = (work / f"{mod}.py").read_text(encoding="utf-8")
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return [f"module syntax error: {e}"]
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module.split(".")[0]]
        probs += [f"non-stdlib import '{n}' (stdlib only)" for n in names
                  if n not in sys.stdlib_module_names and n != "__future__"]
    if "DEMO_ARGS" not in src:
        probs.append("module lacks DEMO_ARGS")
    if len(src.splitlines()) < 60:
        probs.append("module too small to be a real tool")
    if SECRET_RE.search(src + (work / f"test_{mod}.py").read_text(encoding="utf-8")):
        probs.append("possible secret in code")
    if probs:
        return probs
    rc, out = run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], work)
    if rc != 0:
        probs.append("pytest failed:\n" + out[-2500:])
    else:
        n = re.search(r"(\d+) passed", out)
        if not n or int(n.group(1)) < 6:
            probs.append("need at least 6 passing tests")
    rc, out = run([sys.executable, f"{mod}.py", "--help"], work, 30)
    if rc != 0:
        probs.append("--help failed:\n" + out[-800:])
    return probs


def demo_output(work: Path, mod: str) -> tuple[list[str], str]:
    code = (f"import json,{mod};print(json.dumps({mod}.DEMO_ARGS))")
    rc, out = run([sys.executable, "-c", code], work, 30)
    args = json.loads(out.strip().splitlines()[-1]) if rc == 0 else []
    rc, out = run([sys.executable, f"{mod}.py", *args], work, 60)
    if rc != 0 or len(out.strip()) < 40:
        raise RuntimeError(f"demo run failed (rc {rc}): {out[-600:]}")
    return args, out


# ----------------------------------------------------------------------------- build one idea
def build(slug: str, title: str, spec: str, day: str, work: Path) -> dict:
    mod = slug.replace("-", "_")
    others = ", ".join(sorted(existing_slugs()))
    print(f"→ building {title} ({slug})", flush=True)
    module = fence(ask(f"""Build the tool below as ONE Python file `{mod}.py`.

Tool: {title}
Spec: {spec}
Other tools already in the portfolio (do not duplicate them): {others}

Hard requirements:
- Python 3.10+ standard library ONLY. Works fully offline. 120-280 lines. Type hints, docstrings.
- Module docstring: first line is a one-sentence pitch; then 2-4 lines on the method/standard used.
- Pure, testable calculation functions (raise ValueError on invalid input) separate from the CLI.
- Built-in reference tables for Indian conditions where useful, each with a comment naming the source
  and marking typical values as overridable defaults. Units in names (e.g. area_ha, depth_mm).
- argparse CLI: `def main(argv: list[str] | None = None) -> int`, subcommands if natural, a `--json`
  flag for machine output, friendly aligned text output with units and a short practical advice line.
- A module-level constant `DEMO_ARGS: list[str]` with CLI args that give a realistic, meaningful
  Indian example offline.
- End with: if __name__ == "__main__":\\n    raise SystemExit(main())
Return only the code in one ```python block."""))
    (work / f"{mod}.py").write_text(module, encoding="utf-8")
    tests = fence(ask(f"""Write pytest tests `test_{mod}.py` for this module. Import it with `import {mod}`.
- 8-12 tests. Check calculated values against numbers you work out by hand from the formulas (use
  pytest.approx with a sensible tolerance), edge cases, ValueError on bad input, and that
  `{mod}.main({mod}.DEMO_ARGS) == 0` prints output (capsys) and that --json output parses.
- No network, no files outside tmp_path. Return only the code in one ```python block.

```python
{module}```"""))
    (work / f"test_{mod}.py").write_text(tests, encoding="utf-8")

    for rnd in range(3):  # first check + max 2 repair rounds
        probs = gate_code(work, mod)
        if not probs:
            break
        print(f"  gate round {rnd + 1}: {probs[0][:300]}", flush=True)
        if rnd == 2:
            raise RuntimeError("quality gate failed after 2 repairs: " + probs[0][:800])
        fix = ask(f"""The tool below fails its quality gate. Problems:
{chr(10).join(probs)[:3000]}

Fix the real cause. If the module's maths/logic is right and a test expectation is wrong, fix the test;
if the module is wrong, fix the module. Return the FULL corrected file(s) in blocks labelled
```python file=module  and/or  ```python file=tests  (only the files you changed).

```python file=module
{(work / f"{mod}.py").read_text(encoding="utf-8")}```

```python file=tests
{(work / f"test_{mod}.py").read_text(encoding="utf-8")}```""")
        new_mod, new_tests = fence(fix, "file=module"), fence(fix, "file=tests")
        if new_mod.strip():
            (work / f"{mod}.py").write_text(new_mod, encoding="utf-8")
        if new_tests.strip():
            (work / f"test_{mod}.py").write_text(new_tests, encoding="utf-8")

    args, demo = demo_output(work, mod)
    _, helptext = run([sys.executable, f"{mod}.py", "--help"], work, 30)
    _, tout = run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], work)
    ntests = int(re.search(r"(\d+) passed", tout).group(1))
    cmd = f"python {mod}.py " + " ".join(args)
    (work / "demo.txt").write_text(f"$ {cmd}\n{demo}", encoding="utf-8")
    pitch = (ast.get_docstring(ast.parse((work / f"{mod}.py").read_text(encoding="utf-8"))) or title)
    pitch = pitch.strip().splitlines()[0].strip().rstrip(".")

    heads = ["## Problem", "## Who it helps in Indian agriculture", "## How to run", "## How it works",
             "## Tests", "## Limits"]
    readme = ""
    for _ in range(2):
        readme = fence(ask(f"""Write README.md for this tool. Plain, confident English for Indian farmers,
extension officers and Agri Engg students; no hype, no emojis beyond one in the title.
Title: "# {title}" then the one-line pitch. Use exactly these sections in order: {", ".join(heads)}.
- Problem: the real-world pain, concrete Indian context.
- Who it helps: 3-5 bullets of specific users and how.
- How to run: no install needed (Python 3.10+ stdlib); show `{cmd}` plus 1-2 other useful commands
  taken from the --help below, and paste a short excerpt of the real demo output in a code block.
- How it works: the method/standard and formulas in brief.
- Tests: `pip install pytest && python -m pytest -q` ({ntests} tests).
- Limits: honest assumptions and defaults to adjust locally.
End with: "MIT © Swanix Labs · built by the Swanix daily builder".
Return only the markdown in one ```markdown block.

Module docstring + help:
{pitch}
{helptext[:1500]}

Demo output:
{demo[:2000]}"""))
        if all(h in readme for h in heads):
            break
    else:
        raise RuntimeError("README missing required sections")
    (work / "README.md").write_text(readme, encoding="utf-8")
    shutil.copy(PROJECTS / "2026-12-09-krishi-translate" / "LICENSE", work / "LICENSE")
    for junk in work.rglob("__pycache__"):
        shutil.rmtree(junk, ignore_errors=True)
    return {"slug": slug, "title": title, "pitch": pitch, "tests": ntests, "mod": mod}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="build + test into ./out, change nothing")
    ap.add_argument("--idea", help="build this idea slug instead of the next in the queue")
    ap.add_argument("--date", help="override build date (YYYY-MM-DD, IST)")
    a = ap.parse_args()
    day = a.date or datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    if not a.dry_run and any(p.name.startswith(day) for p in PROJECTS.iterdir()):
        print(f"already built a project for {day}; one per day, nothing to do")
        return 0
    ideas = queue(a.idea)
    if not ideas:
        print("::error::no unbuilt ideas left in ideas.md queue - add more")
        return 1
    for slug, title, spec in ideas[:2]:
        tmp = Path(tempfile.mkdtemp(prefix="build-"))
        try:
            info = build(slug, title, spec, day, tmp)
        except AIUnavailable as e:
            print(f"::error::AI unavailable, nothing built and no idea marked failed. {str(e)[:600]}")
            print("::error::Fix: add a free GEMINI_API_KEY (or GROQ_API_KEY / OPENROUTER_API_KEY) secret to "
                  "this repo under Settings > Secrets and variables > Actions; the next run uses it.")
            return 1
        except Exception as e:
            print(f"::warning::{slug} not shipped: {str(e)[:500]}")
            if not a.dry_run:
                mark_idea(slug, "!", f"⚠️ failed quality gate {day}")
            continue
        folder = f"{day}-{slug}"
        if a.dry_run:
            dest = ROOT / "out" / folder
            shutil.rmtree(dest, ignore_errors=True)
            shutil.copytree(tmp, dest)
            print(f"DRY RUN OK: {info['title']} · {info['tests']} tests pass · files in out/{folder}")
            print((dest / "demo.txt").read_text(encoding="utf-8")[:1500])
            return 0
        shutil.copytree(tmp, PROJECTS / folder)
        add_gallery_row(f"| {day} | [{info['title']}](projects/{folder}) | {info['pitch']} | "
                        f"Python (stdlib) · CLI | [Demo output](projects/{folder}/demo.txt) | "
                        f"✅ {info['tests']} tests pass |")
        mark_idea(slug, "x", f"✅ built {day}")
        Path(os.environ.get("RUNNER_TEMP", "/tmp"), "build_msg.txt").write_text(
            f"Daily agri build {day}: {info['title']}\n\n{info['pitch']}\n", encoding="utf-8")
        print(f"SHIPPED: {info['title']} → projects/{folder} ({info['tests']} tests pass)")
        return 0
    print("::error::no idea passed the quality gate today; nothing published")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
