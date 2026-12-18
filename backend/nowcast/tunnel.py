"""A public https address for this laptop, so a phone can use Nowcast away from home.

Cloudflare's free quick tunnel: no account, no router settings. The address is new each time the
app starts. Anyone reaching the app through it needs the passcode once; after that their browser
remembers it. On this computer and the home network nothing changes.
"""

import asyncio
import atexit
import logging
import re
import secrets
import shutil
import signal
import sys
from pathlib import Path

log = logging.getLogger(__name__)
# The address can take a minute to start working, and Cloudflare gives quick tunnels no uptime
# promise. For a fixed address, set up a named tunnel with a free Cloudflare account instead.

ADDRESS = re.compile(rb"https://[a-z0-9-]+\.trycloudflare\.com")
WAIT_SECONDS = 30
COOKIE = "nowcast_key"


def passcode(settings) -> str:
    """NOWCAST_PASSCODE, or one made once and kept in data/ so a phone stays let in."""
    if settings.passcode:
        return settings.passcode
    kept = Path(settings.db_path).parent / "passcode.txt"
    if not kept.exists():
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(secrets.token_urlsafe(9))
    return kept.read_text().strip()


def through_tunnel(headers, host: str) -> bool:
    """Cloudflare adds this header to every request it carries; local requests never have it."""
    return "cf-connecting-ip" in headers or host.endswith(".trycloudflare.com")


async def open_tunnel(port: int) -> tuple[asyncio.subprocess.Process, str] | None:
    """Starts cloudflared and waits for its address. None when it is missing or fails."""
    binary = shutil.which("cloudflared")
    if not binary:
        log.warning("NOWCAST_TUNNEL is on but cloudflared is not installed")
        return None
    proc = await asyncio.create_subprocess_exec(
        binary, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        preexec_fn=_die_with_parent if sys.platform == "linux" else None,
    )  # fmt: skip

    async def address() -> str | None:
        while line := await proc.stderr.readline():
            if found := ADDRESS.search(line):
                return found.group().decode()
        return None

    try:
        url = await asyncio.wait_for(address(), WAIT_SECONDS)
    except TimeoutError:
        url = None
    if not url:
        log.warning("cloudflared gave no address; carrying on without the tunnel")
        proc.kill()
        return None
    _keep.add(asyncio.create_task(_drain(proc)))
    atexit.register(_stop, proc)  # cloudflared would otherwise outlive Nowcast
    return proc, url


_keep: set[asyncio.Task] = set()


def _die_with_parent() -> None:
    """Linux: the kernel stops cloudflared when Nowcast goes, however it goes."""
    import ctypes

    ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG


def _stop(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is None:
        proc.kill()


async def _drain(proc: asyncio.subprocess.Process) -> None:
    """Keeps reading cloudflared's log so it never blocks on a full pipe."""
    while await proc.stderr.readline():
        pass
