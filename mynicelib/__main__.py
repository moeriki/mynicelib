"""CLI for a live round-trip against the real gate (via the cloud relay by default).

    python3 -m mynicelib status
    python3 -m mynicelib step              # step-by-step (001) — what the app tile sends
    python3 -m mynicelib open|close|stop
    python3 -m mynicelib listen           # print pushed state events until Ctrl-C

Credentials are read from a ``.env.local``-style file (``--env``, default ``.env.local``)
with the ``NHK_*`` keys captured in chunk 1:
    NHK_USERNAME, NHK_SOURCE, NHK_TARGET_MAC, NHK_PAIRING_PASSWORD,
    NHK_RELAY_HOST, NHK_RELAY_PORT

NOTE: ``step``/``open``/``close``/``stop`` physically move the gate; ``status``/``listen``
are read-only. This opens an authenticated TLS session to the external relay — run it
only when you intend to hit the live device. ``step`` is the only byte-verified move
command (it reproduces the app tile); ``open``/``close``/``stop`` use the "as remote"
codes and only work where the gate's hardware advertises them.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from .client import RELAY_HOST, RELAY_PORT, GateClient


def _load_env(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def _client_from_env(env: dict[str, str], timeout: float) -> GateClient:
    try:
        return GateClient(
            username=env["NHK_USERNAME"],
            source=env["NHK_SOURCE"],
            target=env["NHK_TARGET_MAC"],
            pairing_password=env["NHK_PAIRING_PASSWORD"],
            host=env.get("NHK_RELAY_HOST", RELAY_HOST),
            port=int(env.get("NHK_RELAY_PORT", RELAY_PORT)),
            timeout=timeout,
        )
    except KeyError as exc:
        sys.exit(f"missing required env key: {exc}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mynicelib", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["status", "step", "open", "close", "stop", "listen"])
    parser.add_argument("--env", default=".env.local", help="env file with NHK_* keys")
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")

    env = _load_env(Path(args.env))
    client = _client_from_env(env, args.timeout)

    with client:
        print(f"connected (session id={client._session.id})", file=sys.stderr)  # noqa: SLF001
        if args.command == "status":
            print(client.status().value)
        elif args.command == "step":
            client.step()
            print("step command sent")
        elif args.command == "open":
            client.open()
            print("open command sent")
        elif args.command == "close":
            client.close_gate()
            print("close command sent")
        elif args.command == "stop":
            client.stop()
            print("stop command sent")
        elif args.command == "listen":
            client.add_status_listener(lambda s: print(f"event: {s.value}"))
            print("listening for events (Ctrl-C to stop)…", file=sys.stderr)
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
