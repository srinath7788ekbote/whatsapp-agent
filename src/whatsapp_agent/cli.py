"""Command line: whatsapp-agent init-config | doctor | sync | classify | profile | export | run | show | decide | cleanup | insights | writing | connect."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path

from . import cleanup, connect, insights, tools, writing
from .bridge_source import BridgeSource, BridgeUnavailable, connect_readonly
from .classify import BUCKETS, classify_all
from .config import EXAMPLE_CONFIG, Config, default_config_path, load_config
from .export import export_csv
from .ingest import sync
from .store import Store
from .style import build_festival_corpus, build_profiles


def _print(obj: object) -> None:
    print(
        obj if isinstance(obj, str) else json.dumps(obj, indent=2, ensure_ascii=False, default=str)
    )


# ------------------------------------------------------------------ doctor


def _bridge_token(cfg: Config) -> str | None:
    env = os.environ.get("WHATSAPP_BRIDGE_TOKEN", "").strip()
    if env:
        return env
    token_file = cfg.bridge_whatsmeow_db.parent / ".bridge-token"
    return token_file.read_text().strip() if token_file.is_file() else None


def probe_write_route(cfg: Config, timeout: float = 3.0) -> tuple[str, str]:
    """GET (never POST) the send route and expect the read-only guard's 403.

    An unpatched bridge answers a GET on /api/send with 405 and sends nothing.
    """
    token = _bridge_token(cfg)
    if not token:
        return "skip", "no bridge token found; start the bridge once first"
    req = urllib.request.Request(
        f"{cfg.bridge_api_url}/send", method="GET", headers={"Authorization": f"Bearer {token}"}
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # loopback, no proxy
    try:
        with opener.open(req, timeout=timeout) as resp:
            return "fail", f"/api/send answered {resp.status}; the bridge is NOT the hardened build"
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        if exc.code == 403 and "read-only bridge" in body:
            return "ok", "write routes are blocked (403 from the read-only guard)"
        return "fail", f"/api/send answered {exc.code}; the bridge is NOT the hardened build"
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        return "skip", f"bridge not reachable ({exc}); run doctor again while it runs"


def doctor(cfg: Config) -> int:
    checks: list[tuple[str, str, str]] = []

    def add(name: str, status: str, detail: str) -> None:
        checks.append((status, name, detail))

    add("config", "ok", str(cfg.source_path))
    onedrive = cfg.onedrive_paths()
    add(
        "outside OneDrive",
        "fail" if onedrive else "ok",
        ", ".join(map(str, onedrive)) if onedrive else "all paths outside OneDrive",
    )

    for label, path, required in (
        ("messages.db", cfg.bridge_messages_db, True),
        ("whatsapp.db", cfg.bridge_whatsmeow_db, False),
    ):
        try:
            conn = connect_readonly(path)
            try:
                conn.execute("CREATE TABLE agent_write_probe (x)")
                add(f"{label} read-only", "fail", "a write succeeded; read-only open is broken")
            except sqlite3.OperationalError:
                add(f"{label} read-only", "ok", str(path))
            finally:
                conn.close()
        except BridgeUnavailable as exc:
            add(f"{label} read-only", "fail" if required else "warn", str(exc))

    with Store(cfg.store_path) as store:
        add("store", "ok", str(cfg.store_path))
        saved = store.conn.execute(
            "SELECT COUNT(*) FROM contacts WHERE full_name IS NOT NULL"
        ).fetchone()[0]
        add(
            "saved contacts",
            "ok" if saved else "warn",
            f"{saved} synced" if saved else "none synced yet; delete suggestions stay in review",
        )
        last = store.get_meta("last_sync")
        add(
            "last sync",
            "ok" if last else "warn",
            last["at"] if last else "never; run `whatsapp-agent run`",
        )

    status, detail = probe_write_route(cfg)
    add("bridge write routes", status, detail)

    for status, name, detail in checks:
        print(f"[{status.upper():4}] {name}: {detail}")
    return 1 if any(s == "fail" for s, _, _ in checks) else 0


# ------------------------------------------------------------------ commands


def _sync(cfg: Config, store: Store) -> None:
    result = sync(BridgeSource(cfg.bridge_messages_db, cfg.bridge_whatsmeow_db), store)
    _print({"synced": result.__dict__})


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        prog="whatsapp-agent", description="Read-only WhatsApp triage and style profile."
    )
    parser.add_argument(
        "--config", type=Path, help=f"config file (default {default_config_path()})"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init-config", help="write an example config to edit")
    p.add_argument("--force", action="store_true", help="overwrite an existing config")
    sub.add_parser("doctor", help="check paths, read-only access and the bridge guard")
    sub.add_parser("sync", help="copy chats, messages and contacts from the bridge (read-only)")
    sub.add_parser("classify", help="bucket every chat")
    sub.add_parser("profile", help="build the style profile and festival corpus")
    p = sub.add_parser("export", help="write the triage CSV")
    p.add_argument("--all", action="store_true", help="include keep and ignore buckets")
    sub.add_parser("run", help="sync, classify, profile and export")
    p = sub.add_parser("show", help="list chats in a bucket")
    p.add_argument("bucket", choices=BUCKETS)
    p.add_argument("--limit", type=int, default=30)
    p = sub.add_parser(
        "decide", help="record your own decision for a chat (the agent's store only)"
    )
    p.add_argument("chat_jid")
    p.add_argument("bucket", choices=BUCKETS)
    p.add_argument("--note", default=None)
    p = sub.add_parser("cleanup", help="clean-up list; see `cleanup --help`", add_help=False)
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p = sub.add_parser(
        "insights",
        help="what people ask, promise and wait for; see `insights --help`",
        add_help=False,
    )
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p = sub.add_parser(
        "writing",
        help="how you write to each person, and drafts in that style; see `writing --help`",
        add_help=False,
    )
    p.add_argument("rest", nargs=argparse.REMAINDER)
    sub.add_parser("connect", help="add the MCP server to the Claude apps on this computer")
    # REMAINDER does not take options first, so hand everything after these commands over by hand.
    argv = list(sys.argv[1:] if argv is None else argv)
    cut = min(
        (argv.index(c) + 1 for c in ("cleanup", "insights", "writing") if c in argv),
        default=len(argv),
    )
    args = parser.parse_args(argv[:cut])

    if args.cmd == "connect":
        return connect.main()
    if args.cmd == "init-config":
        path = args.config or default_config_path()
        if path.exists() and not args.force:
            print(f"{path} already exists; use --force to overwrite.")
            return 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(EXAMPLE_CONFIG, encoding="utf-8")
        print(f"Wrote {path}. You can add numbers there that must never be suggested for deletion.")
        return 0

    try:
        cfg = load_config(args.config)
    except (FileNotFoundError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2

    if args.cmd == "doctor":
        return doctor(cfg)

    try:
        if args.cmd == "cleanup":
            return cleanup.main(argv[cut:], cfg)
        if args.cmd == "insights":
            return insights.main(argv[cut:], cfg)
        if args.cmd == "writing":
            return writing.main(argv[cut:], cfg)
        with Store(cfg.store_path) as store:
            if args.cmd in ("sync", "run"):
                _sync(cfg, store)
            if args.cmd in ("classify", "run"):
                _print({"buckets": classify_all(store, cfg)})
            if args.cmd in ("profile", "run"):
                _print(
                    {
                        "style_scopes": build_profiles(store, cfg),
                        "festival_examples": build_festival_corpus(store, cfg),
                    }
                )
            if args.cmd in ("export", "run"):
                path, n = export_csv(
                    store, cfg.export_dir, include_keep=getattr(args, "all", False)
                )
                print(f"Exported {n} chats to {path}")
            if args.cmd == "show":
                for r in tools.list_chats(store, args.bucket, args.limit):
                    print(
                        f"{r['confidence']:.2f}  {r['name']}  [{', '.join(r['reasons'])}]  {r['chat_jid']}"
                    )
            if args.cmd == "decide":
                store.record_decision(args.chat_jid, "user", args.bucket, args.note)
                print(f"Recorded: {args.chat_jid} -> {args.bucket} (the agent's store only)")
    except BridgeUnavailable as exc:
        print(f"{exc}\nIs the bridge store path in the config right?", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
