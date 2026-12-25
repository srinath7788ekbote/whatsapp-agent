"""Sort one-to-one chats into WhatsApp lists: Orders, Saved, Unknown.

WhatsApp already has a tab for groups. This module only decides who goes where and writes a plan
file next to the store. It never talks to the bridge: the owner starts the bridge with the plan
(`run-bridge.ps1 -ListAction fill`), and only after a yes to exactly that plan.

`watch_lists` keeps a second plan up to date for a bridge that runs with `-ListAuto`.
"""

from __future__ import annotations

import csv
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

from .bridge_source import BridgeSource, BridgeUnavailable
from .classify import classify_all
from .cleanup import _require_contacts, load_chats, show_phone, write_json
from .config import Config
from .ingest import sync
from .store import Store
from .watch import newest_row, show

LISTS = ("Orders", "Saved", "Unknown")
POLL_SECONDS = 60
REFRESH_SECONDS = 600  # a newly saved contact brings no message, so look now and then anyway

ORDER_RE = re.compile(
    r"(?i)(\byour (?:order|parcel|shipment|package|refund|delivery)\b|\border (?:id|no|number|#)|"
    r"\bawb\b|\bout for delivery\b|\bdelivered\b|\bdispatched\b|\bshipped\b|\brefunded\b|"
    r"\binvoice\b)"
)


def choices_path(cfg: Config) -> Path:
    return cfg.store_path.parent / "chat-lists.json"


def plan_path(cfg: Config) -> Path:
    return cfg.store_path.parent / "chat-lists-plan.json"


def auto_path(cfg: Config) -> Path:
    return cfg.store_path.parent / "chat-lists-auto.json"


def load_choices(cfg: Config) -> dict[str, str]:
    """Chats the owner placed by hand: id -> list."""
    path = choices_path(cfg)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def pick(chat: dict[str, Any], choices: dict[str, str]) -> str:
    """The one list for a chat. The owner's choice wins, then the address book."""
    if chosen := choices.get(chat["id"]):
        return chosen
    if chat["saved"]:
        return "Saved"
    # A person can write "your order" too, so a chat the owner answered needs a business account.
    shop = chat["business"] or not any(m["from_me"] for m in chat["msgs"])
    if shop and any(ORDER_RE.search(m["content"] or "") for m in chat["msgs"] if not m["from_me"]):
        return "Orders"
    return "Unknown"


def sort_chats(cfg: Config, store: Store) -> dict[str, list[dict[str, Any]]]:
    """Every one-to-one chat in the main view, by list. Archived chats are already out of sight.

    One person can have an old and a new WhatsApp id; the phone shows one chat, so it counts once.
    """
    _require_contacts(store)
    choices = load_choices(cfg)
    found: dict[str, list[dict[str, Any]]] = {name: [] for name in LISTS}
    people: set[str] = set()
    for chat in load_chats(cfg, store, include_saved=True):
        if chat["kind"] == "direct" and not chat["archived"] and chat["person"] not in people:
            people.add(chat["person"])
            found[pick(chat, choices)].append(chat)
    return found


def choose(cfg: Config, store: Store, one: str, name: str) -> None:
    """Remember that the owner wants this chat in this list."""
    if name not in LISTS:
        raise ValueError(f"no list {name!r}; use one of {', '.join(LISTS)}")
    if one not in {c["id"] for c in load_chats(cfg, store, include_saved=True)}:
        raise ValueError(f"no chat with id {one}")
    write_json(choices_path(cfg), load_choices(cfg) | {one: name})


def as_plan(found: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    return {"lists": [{"name": n, "chats": [c["jid"] for c in cs]} for n, cs in found.items()]}


def write_plan(cfg: Config, found: dict[str, list[dict[str, Any]]]) -> Path:
    path = plan_path(cfg)
    write_json(path, as_plan(found))
    return path


def update_auto_plan(cfg: Config, store: Store) -> bool:
    """Write the plan for -ListAuto if it changed. Says whether it did."""
    path = auto_path(cfg)
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"lists": []}
    orders = {jid for entry in old["lists"] if entry["name"] == "Orders" for jid in entry["chats"]}
    found = sort_chats(cfg, store)
    # Answering a shop does not make it an unknown number.
    choices = load_choices(cfg)
    stay = [c for c in found["Unknown"] if c["jid"] in orders and c["id"] not in choices]
    found["Orders"] += stay
    found["Unknown"] = [c for c in found["Unknown"] if c not in stay]
    plan = as_plan(found)
    for entry in plan["lists"]:
        entry["chats"].sort()  # the order of chats changes with every message
    if plan == old:
        return False
    write_json(path, plan)
    return True


def watch_lists(cfg: Config, once: bool = False) -> int:
    """Keep the automatic plan up to date until the user stops it."""
    show("Keeping the plan for the WhatsApp lists up to date. The bridge puts it into WhatsApp.")
    copied, looked = -1, 0.0
    while True:
        try:
            row = newest_row(cfg)
            if row != copied or time.time() - looked >= REFRESH_SECONDS:
                with Store(cfg.store_path) as store:
                    sync(BridgeSource(cfg.bridge_messages_db, cfg.bridge_whatsmeow_db), store)
                    classify_all(store, cfg)
                    if update_auto_plan(cfg, store):
                        show("The plan changed.")
                copied, looked = row, time.time()
        except (BridgeUnavailable, sqlite3.OperationalError, ValueError) as exc:
            show(f"Will try again: {exc}")  # busy, or the contacts are not there yet
        if once:
            return 0
        time.sleep(POLL_SECONDS)


def cmd_lists(cfg: Config, store: Store) -> None:
    """Show who goes where, and write the plan and a readable copy of it."""
    found = sort_chats(cfg, store)
    path = write_plan(cfg, found)
    readable = path.with_suffix(".csv")
    with readable.open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(["List", "Name", "Phone", "Business", "Chat id"])
        for name, chats in found.items():
            for c in chats:
                shown = c["saved"] or c["name"]
                shown = f"'{shown}" if shown[:1] in "=+-@" and shown else shown
                out.writerow([name, shown, show_phone(c), "yes" if c["business"] else "", c["id"]])
    for name, chats in found.items():
        print(f"{name}: {len(chats)}")
        for c in chats:
            print(f"  {c['id']}  {c['saved'] or c['name'] or show_phone(c)}")
    print(f"plan: {path}\nto read: {readable}")
