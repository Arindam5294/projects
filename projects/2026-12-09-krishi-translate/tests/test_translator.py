import pytest
from krishitranslate.translator import (
    normalize_lang, extract_text, detect_indian_text,
    translate_text, build_handout, KrishiError,
)

def test_normalize_lang():
    assert normalize_lang("hi") == "hi"
    assert normalize_lang("Telugu") == "te"
    with pytest.raises(KrishiError):
        normalize_lang("klingon")

def test_detect_indian_text():
    assert detect_indian_text("यह एक परीक्षण है")
    assert not detect_indian_text("This is plain English advisory text.")

def test_extract_text_missing_pdf():
    with pytest.raises(Exception):
        extract_text("does-not-exist.pdf")

def test_translate_requires_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(KrishiError):
        translate_text("Hello farmer", "hi")

def test_build_handout_contains_both():
    html = build_handout("Spray after rain", "बारिश के बाद छिड़काव करें", "hi")
    assert "गारिश के बाद" in html or "बारिश" in html
    assert "Spray after rain" in html
    assert "lang=" in html

def test_preview_html():
    from krishitranslate.translator import preview_html
    assert "<html" in preview_html("a", "b", "hi")
