"""Says on a GitHub release which file is for which device.

Each download is shown as "Install this for ...", and the notes open with a guide. The files keep
their names, so links to them (and the apps' Update button) still work. Safe to run again.

Run: python3 tools/label_release.py v0.1.2   (needs the gh command, signed in)
"""

import json
import os
import subprocess
import sys

REPO = os.environ.get("GITHUB_REPOSITORY", "Fan-07/nowcast")
SITE = "https://nowcast-f4ho.onrender.com"
START, END = "<!-- install-guide -->", "<!-- /install-guide -->"

# file ending, device in the guide, label on the download; the one to pick first comes first
FILES = [
    (".apk", "Android phone or tablet", "Install this for Android phones and tablets (.apk)"),
    ("-setup.exe", "Windows PC", "Install this for Windows PCs (.exe)"),
    (".dmg", "Mac with an Apple chip (M1 or newer)", "Install this for Macs with an Apple chip, M1 or newer (.dmg)"),
    (".deb", "Linux: Ubuntu, Debian, Mint", "Install this for Ubuntu, Debian and Mint Linux (.deb)"),
    (".rpm", "Linux: Fedora, openSUSE", "Install this for Fedora and openSUSE Linux (.rpm)"),
    (".AppImage", "Any other Linux", "Use this for any other Linux, no install needed (.AppImage)"),
    (".msi", None, "Windows PCs, for IT admins: most people want the .exe (.msi)"),
    (".app.tar.gz", None, "Macs with an Apple chip, no installer: most people want the .dmg (.app.tar.gz)"),
]  # fmt: skip


def gh(*args: str, body: dict | None = None) -> dict:
    command = ["gh", "api", *args, *(["--input", "-"] if body else [])]
    sent = json.dumps(body) if body else None
    return json.loads(subprocess.run(command, input=sent, text=True, check=True, stdout=-1).stdout)


def guide(assets: list[dict]) -> str:
    rows = []
    for ending, device, _ in FILES:
        for a in assets:
            if device and a["name"].endswith(ending):
                rows.append(f"| **{device}** | [{a['name']}]({a['browser_download_url']}) |")
    rows.append(
        f"| **iPhone or iPad** | no file: open [Nowcast]({SITE}) in Safari, then Share → Add to Home Screen |"
    )
    return "\n".join(
        [
            START,
            "## Which one do I install?",
            "",
            "| your device | install this |",
            "|---|---|",
            *rows,
            END,
        ]
    )


def main(tag: str) -> None:
    release = gh(f"repos/{REPO}/releases/tags/{tag}")
    for a in release["assets"]:
        label = next((text for ending, _, text in FILES if a["name"].endswith(ending)), None)
        if label and a["label"] != label:
            gh("-X", "PATCH", f"repos/{REPO}/releases/assets/{a['id']}", body={"label": label})
        print(a["name"], "->", label)
    notes = release["body"] or ""
    if START in notes and END in notes:
        notes = notes[: notes.index(START)] + notes[notes.index(END) + len(END) :]
    body = f"{guide(release['assets'])}\n\n{notes.strip()}\n"
    gh("-X", "PATCH", f"repos/{REPO}/releases/{release['id']}", body={"body": body})


if __name__ == "__main__":
    main(sys.argv[1])
