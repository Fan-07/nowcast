"""Guards the separation that lets a visual overhaul restyle the page without touching logic."""

import re
import shutil
import subprocess
from typing import get_args

import pytest
from nowcast.config import ROOT
from nowcast.engine.outlook import Condition

FRONTEND = ROOT / "frontend"
TOKENS = FRONTEND / "styles" / "tokens.css"
PALETTE = FRONTEND / "js" / "map" / "palette.js"
OWN_CSS = list((FRONTEND / "styles").rglob("*.css"))
OWN_JS = list((FRONTEND / "js").rglob("*.js"))
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\(")


def test_no_inline_styles():
    html = (FRONTEND / "index.html").read_text()
    assert "style=" not in html and "<style" not in html
    for path in OWN_JS:
        # A label position Google leaves to the page, and what MapLibre calls its list of layers.
        text = (
            path.read_text()
            .replace("this.holder.style.translate", "")
            .replace("style: openStyle(", "")
        )
        assert ".style" not in text, path
        assert not re.search(r"""["']style["']""", text), path
        assert "innerHTML" not in text, path  # markup comes from dom.js only


def test_raw_values_live_only_in_tokens():
    for path in OWN_CSS:
        if path.name != "tokens.css":
            assert not COLOUR.search(path.read_text()), f"raw colour in {path.name}"


def test_every_variable_used_is_defined_and_every_token_is_used():
    def names(text):
        return set(re.findall(r"(?<![\w-])(--[\w-]+)\s*:", text))

    tokens = names(TOKENS.read_text())
    defined = tokens.union(*(names(p.read_text()) for p in OWN_CSS))  # some set a local one
    used = set()
    for path in OWN_CSS:
        for name in re.findall(r"var\((--[\w-]+)", path.read_text()):
            assert name in defined, f"{name} in {path.name} is never defined"
            used.add(name)
    used |= {f"--{t}" for t in re.findall(r'token\("([\w-]+)"\)', PALETTE.read_text())}
    assert tokens <= used, f"unused tokens: {tokens - used}"


def test_every_condition_has_a_colour_for_panels_and_for_the_map():
    css = TOKENS.read_text()
    for condition in get_args(Condition):
        assert f"--weather-{condition.replace('_', '-')}:" in css


def test_only_api_js_talks_to_the_server():
    for path in OWN_JS:
        if path.name != "api.js":
            text = path.read_text()
            assert not re.search(r"fetch\(|EventSource|[\"`]/api/", text), path


def test_the_page_names_no_models_sources_or_systems():
    text = " ".join(p.read_text() for p in [FRONTEND / "index.html", *OWN_JS])
    words = " ".join(re.findall(r'"([^"\n]*)"', text))
    assert not re.search(
        r"ecmwf|\bgfs\b|open-meteo|ollama|weatherapi|\bllm\b", words, re.IGNORECASE
    )


def test_page_logic():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    tests = sorted(map(str, (FRONTEND / "tests").glob("*.test.mjs")))
    run = subprocess.run([node, "--test", *tests], check=False, capture_output=True, text=True)
    assert run.returncode == 0, run.stdout


def test_installable():
    import json

    manifest = json.loads((FRONTEND / "manifest.json").read_text())
    sizes = {i["sizes"] for i in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes and manifest["display"] == "standalone"
    assert all((FRONTEND / i["src"]).exists() for i in manifest["icons"])
    page = (FRONTEND / "index.html").read_text()
    assert 'rel="manifest"' in page and 'rel="apple-touch-icon"' in page
    assert "/api/" in (FRONTEND / "sw.js").read_text()  # weather is never served from the cache
