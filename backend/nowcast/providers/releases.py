"""The newest Nowcast release on GitHub, so the apps can offer an update. Needs no key.

GitHub lets a server without a key ask 60 times an hour, so the answer is kept for an hour.
"""

import time

import httpx

from .base import get_json

KEEP_SECONDS = 3600
_kept: dict[str, tuple[float, dict]] = {}


def _version(tag: str) -> str:
    return tag.strip().removeprefix("v")


async def latest(client: httpx.AsyncClient, repo: str, now: float | None = None) -> dict:
    """{version, url, apk}: the release page and the Android file. Raises SourceError."""
    now = time.time() if now is None else now
    hit = _kept.get(repo)
    if hit and now - hit[0] < KEEP_SECONDS:
        return hit[1]
    body = await get_json(
        client,
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"Accept": "application/vnd.github+json"},
    )
    apk = next(
        (a["browser_download_url"] for a in body.get("assets") or [] if a["name"].endswith(".apk")),
        "",
    )
    found = {
        "version": _version(body.get("tag_name", "")),
        "url": body.get("html_url", ""),
        "apk": apk,
    }
    _kept[repo] = (now, found)
    return found
