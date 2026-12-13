"""Guards the separation that lets a visual overhaul restyle the page without touching logic."""

import re

from nowcast.config import ROOT

FRONTEND = ROOT / "frontend"
OWN_CSS = [p for p in (FRONTEND / "styles").glob("*.css")]
OWN_JS = [p for p in (FRONTEND / "js").rglob("*.js")]
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(")


def test_no_inline_styles():
    html = (FRONTEND / "index.html").read_text()
    assert "style=" not in html and "<style" not in html
    for path in OWN_JS:
        text = path.read_text()
        assert ".style" not in text, path
        assert not re.search(r"""["']style["']""", text), path
        assert "innerHTML" not in text, path  # markup comes from dom.js only


def test_raw_values_live_only_in_tokens():
    for path in OWN_CSS:
        if path.name != "tokens.css":
            assert not COLOUR.search(path.read_text()), f"raw colour in {path.name}"


def test_every_variable_used_is_defined():
    defined = set(re.findall(r"(--[\w-]+)\s*:", (FRONTEND / "styles" / "tokens.css").read_text()))
    for path in OWN_CSS:
        for name in re.findall(r"var\((--[\w-]+)\)", path.read_text()):
            assert name in defined, f"{name} in {path.name} is not in tokens.css"


def test_requested_token_names_exist():
    tokens = (FRONTEND / "styles" / "tokens.css").read_text()
    for name in ("--bg-primary", "--surface-card", "--text-primary", "--accent-alert"):
        assert f"{name}:" in tokens


def test_only_api_js_talks_to_the_server():
    for path in OWN_JS:
        if path.name != "api.js":
            text = path.read_text()
            assert "fetch(" not in text and "EventSource" not in text, path
