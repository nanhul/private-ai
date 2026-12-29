"""Match local Thunderbird mbox files to bridge folders by Message-ID.

Only verified, unique matches are saved. No mail is modified or transmitted.
Run with --apply to merge matches into the local configuration.
"""
import argparse
import configparser
import json
import os
import re
from pathlib import Path
from urllib.parse import unquote

import httpx
from private_ai import core
from private_ai import local_store


def profiles():
    base = Path(os.environ["APPDATA"]) / "Thunderbird"
    ini = configparser.ConfigParser(interpolation=None)
    if not ini.read(base / "profiles.ini"):
        return []
    out = []
    for section in ini.sections():
        if not section.startswith("Profile") or not ini.has_option(section, "Path"):
            continue
        path = Path(ini.get(section, "Path"))
        if ini.getboolean(section, "IsRelative", fallback=True):
            path = base / path
        prefs = path / "prefs.js"
        if not prefs.is_file():
            continue
        values = {}
        for line in prefs.read_text(encoding="utf-8", errors="replace").splitlines():
            match = re.match(r'^user_pref\("([^"]+)",\s*("(?:\\.|[^"\\])*")\);', line)
            if match and (re.fullmatch(r"mail\.account\.account\d+\.server", match[1]) or
                          re.fullmatch(r"mail\.server\.server\d+\.directory(?:-rel)?", match[1])):
                try:
                    values[match[1]] = json.loads(match[2])
                except ValueError:
                    pass
        roots = {}
        for key, server in values.items():
            match = re.fullmatch(r"mail\.account\.(account\d+)\.server", key)
            if not match:
                continue
            relative = values.get("mail.server." + server + ".directory-rel", "")
            absolute = values.get("mail.server." + server + ".directory", "")
            if relative.startswith("[ProfD]"):
                root = path / relative[len("[ProfD]"):].lstrip("/\\")
            elif absolute:
                root = Path(absolute)
            else:
                continue
            roots[match[1]] = root
        out.append(roots)
    return out


def candidates(roots, folder):
    root = roots.get(folder.get("account_id"))
    if not root:
        return []
    pieces = [unquote(x) for x in folder.get("path", "").split("/") if x]
    if not pieces or any(x in (".", "..") or "\\" in x or "/" in x for x in pieces):
        return []
    parent = root
    for piece in pieces[:-1]:
        parent = parent / (piece + ".sbd")
    try:
        return [local_store.local_path(parent / pieces[-1])]
    except (OSError, ValueError):
        return []


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    roots = profiles()
    with httpx.Client(base_url="http://127.0.0.1:8765", timeout=75, trust_env=False,
                      headers={"Authorization": "Bearer " + core.secret("mcp"),
                               "Accept": "application/json, text/event-stream"}) as client:
        def call(name, arguments):
            response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": name, "arguments": arguments}})
            response.raise_for_status()
            result = response.json().get("result", {})
            if result.get("isError") or not result:
                raise RuntimeError("Bridge call failed: " + name)
            if "structuredContent" in result:
                return result["structuredContent"]
            return json.loads(next(c["text"] for c in result["content"] if c["type"] == "text"))

        folders = call("list_folders", {})["folders"]
        mapping = {}
        for folder in folders:
            paths = set(p for profile in roots for p in candidates(profile, folder))
            if not paths:
                continue
            page = call("search_messages", {"folder_id": folder["id"], "query": "", "limit": 1})
            messages = page.get("messages", [])
            mid = local_store.message_id(messages[0].get("header_message_id")) if messages else ""
            if not mid:
                continue
            matches = []
            for path in paths:
                try:
                    if len(local_store.offsets(path).get(mid, [])) == 1:
                        matches.append(path)
                except (OSError, ValueError):
                    continue
            if len(matches) == 1:
                mapping[folder["id"]] = str(matches[0])
    print("Profiles examined:", len(roots), "folders:", len(folders), "verified mbox matches:", len(mapping))
    if args.apply and mapping:
        existing = core.setting("local_mbox", {})
        core.set_setting("local_mbox", {**existing, **mapping})
        print("Verified local mappings saved:", len(mapping))
    elif not args.apply:
        print("No configuration changed. Use --apply to save verified matches.")


if __name__ == "__main__":
    main()
