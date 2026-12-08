# KrishiTranslate 🌾🇮🇳

Turn an English agricultural advisory PDF into a Hindi or regional-language handout — in one command. Built for Indian farmers, KVK officers and extension workers who get advisories they can't easily read.

## Problem
Most crop advisories come in English, but the farmer in the field thinks in Hindi, Telugu, Tamil, Bengali, Marathi… and a PDF wall of English gets ignored. **KrishiTranslate speaks the farmer's language.**

## What it does
1. Extracts text from an advisory PDF.
2. Detects if it's already non-English.
3. Translates to a chosen Indian language (Gemini Flash, free tier).
4. Renders a clean, printer-friendly HTML handout with both languages.

## Run in under 3 commands
```bash
pip install -r requirements.txt
python -m krishitranslate.cli advisory.pdf --lang hi --out handout.html
# open handout.html
```

## Try it live
📄 [Static preview (English → Hindi)](https://arindam5294.github.io/projects/2026-12-09-krishi-translate/preview.html)

## How it works
```
PDF → pdfplumber → detect language → Gemini Flash (OpenAI-compatible)
   → bilingual HTML handout
```
- `translator.py` — the core pipeline, fully tested.
- `cli.py` — command line wrapper.
- No keys in code — reads `GEMINI_API_KEY` from env.
- All numbers/units preserved; temperature 0.2 keeps it faithful.

## API / library
```python
from krishitranslate.translator import extract_text, translate_text, build_handout
text = extract_text("advisory.pdf")
hi = translate_text(text, "hi")
html = build_handout(text, hi, "hi")
```

## Roadmap
- [x] bidi render + print styles
- [ ] zip a batch of advisories
- [ ] WhatsApp / SMS delivery path

## License
MIT © Gurupriya Arindam (Swanix)
