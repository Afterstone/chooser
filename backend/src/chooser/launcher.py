import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from ipaddress import IPv4Address
from pathlib import Path
from urllib.parse import urlsplit

import ifaddr
import uvicorn
from dotenv import load_dotenv

from chooser.application import Settings, create_app

PORT = 8000


@dataclass(frozen=True)
class Server:
    host: str
    settings: Settings


def launch(addresses: list[str], *, choose: Callable[[list[str]], str] | None) -> Server:
    data_dir = Path(os.environ.get("CHOOSER_DATA_DIR", "./data"))
    override = os.environ.get("CHOOSER_SHARE_URL")
    if override:
        url = urlsplit(override)
        if not url.hostname or override.rstrip("/") != f"http://{url.hostname}:{PORT}":
            raise ValueError(f"CHOOSER_SHARE_URL must be an HTTP origin on port {PORT}")
        address = url.hostname
    elif len(addresses) > 1:
        if choose is None:
            raise ValueError("Multiple addresses: set CHOOSER_SHARE_URL or start interactively")
        address = choose(addresses)
    else:
        address = addresses[0] if addresses else "127.0.0.1"
    # Shared meetings need to accept connections from the LAN.
    host = "127.0.0.1" if address in {"127.0.0.1", "localhost"} else "0.0.0.0"  # nosec B104
    provider = "OpenRouter" if os.environ.get("CHOOSER_LLM_REMOTE_MODEL", "").strip() else None
    return Server(host, Settings(data_dir, f"http://{address}:{PORT}", ai_provider=provider))


def _choose(options: list[str]) -> str:
    for index, address in enumerate(options, start=1):
        print(f"{index}. {address}")
    while True:
        answer = input("Select the meeting network by number: ")
        if answer.isdecimal() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]


def main() -> None:
    load_dotenv(Path.cwd() / ".env")
    addresses = {ip.ip for adapter in ifaddr.get_adapters() for ip in adapter.ips if isinstance(ip.ip, str)}
    candidates = sorted(a for a in addresses if not IPv4Address(a).is_loopback and not IPv4Address(a).is_link_local)
    try:
        server = launch(candidates, choose=_choose if sys.stdin.isatty() else None)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    label = "Localhost only" if server.host == "127.0.0.1" else "Share URL"
    print(f"{label}: {server.settings.share_url}", flush=True)
    uvicorn.run(create_app(server.settings), host=server.host, port=PORT, proxy_headers=False)
