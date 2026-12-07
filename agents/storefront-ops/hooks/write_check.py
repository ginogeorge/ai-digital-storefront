"""PostToolUse advisory check for storefront writes (never blocks).

Reads the hook JSON on stdin. Prints a JSON systemMessage / additionalContext only
when something looks wrong; otherwise silent. Any error -> exit 0, no output.

Checks:
  (a) a marketplace write whose payload sets a listing active / published
      (publishing is a human action, never automated)
  (b) a backup file (*.bak*, backup_*.json) was overwritten or edited
  (c) a pipeline script, shell script or rulebook changed, or a marketplace
      write ran: remind to add a changelog entry now, not at session end

Config (environment): STORE_API_HOST - host name of your marketplace API
(default "api.marketplace.example"); used to recognise marketplace calls in shell commands.
"""
import json
import os
import re
import sys
import threading

STORE_API_HOST = os.environ.get("STORE_API_HOST", "api.marketplace.example")
SHELL_TOOLS = ("ssh_command", "run_command", "run_script")

HTTP_WRITE = re.compile(
    r"(-X|--request)\s*['\"]?(POST|PUT|PATCH|DELETE)\b"
    r"|\b(requests|httpx|session)\.(post|put|patch|delete)\s*\("
    r"|method\s*[=:]\s*['\"]?(POST|PUT|PATCH|DELETE)\b", re.I)
PAYLOAD_FLAG = re.compile(r"(^|\s)(-d|--data(-raw|-binary)?|-F|--form)\b|\b(json|data)\s*=", re.I)
# quotes may arrive backslash-escaped inside a shell string
STATE_LIVE = re.compile(
    r"\b(state|status)\s*=\s*\\?['\"]?(active|published|live)\b"
    r"|\\?['\"](state|status)\\?['\"]\s*:\s*\\?['\"](active|published|live)\\?['\"]", re.I)
BACKUP_NAME = re.compile(r"(\.bak[^/\\\s'\"]*|(^|[/\\])backup_[^/\\\s'\"]*\.json)$", re.I)
SHELL_BACKUP_WRITE = re.compile(
    r"(>(?!>)\s*|\btee\s+(-a\s+)?|\b(cp|mv|install)\s[^;&|\n]*\s)"
    r"['\"]?[^\s;&|'\"]*(\.bak[^\s;&|'\"]*|backup_[^\s;&|'\"/]*\.json)['\"]?\s*($|[;&|\n])", re.I)
SCRIPT_PATH = re.compile(r"(^|/)(pipelines|scripts|ops)/[^/]+\.(py|sh)$|(^|/)(claude|runbook)\.md$", re.I)
SHELL_FILE_WRITE = re.compile(r"(>|\btee\b|\bsed\s+-i|\b(cp|mv|install)\s|cat\s*<<)", re.I)
SHELL_SCRIPT_REF = re.compile(r"\S*/(pipelines|scripts|ops)/\S*\.(py|sh)\b", re.I)


def norm(p):
    return str(p).replace("\\", "/").lower()


def strings(obj):
    """All string values in tool_input (shell tools carry the command under different keys)."""
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in strings(v)]
    return []


def file_notes(tool, ti, resp):
    path = ti.get("file_path") or ti.get("path") or ""
    if not path:
        return []
    n = norm(path)
    notes = []
    created = isinstance(resp, dict) and resp.get("type") == "create"
    if BACKUP_NAME.search(n) and not created:
        notes.append(f"(b) WARNING: backup file overwritten or edited: {path}. "
                     "Backups must stay as written; restore from version control or the original.")
    if SCRIPT_PATH.search(n):
        notes.append(f"(c) {path} changed: add a changelog entry now, not at session end.")
    return notes


def shell_notes(ti):
    text = "\n".join(strings(ti))
    notes = []
    store_call = STORE_API_HOST.lower() in text.lower()
    store_write = store_call and HTTP_WRITE.search(text) is not None
    if store_call and STATE_LIVE.search(text) and (store_write or PAYLOAD_FLAG.search(text)):
        notes.append("(a) STOP-CHECK: this marketplace call sets a listing active/published. "
                     "Publishing is a human action; confirm the listing is still a draft and tell the owner.")
    if store_write:
        notes.append("(c) Marketplace write: it must go through the store-writer gate; "
                     "add a changelog entry for the listing change.")
    elif SHELL_FILE_WRITE.search(text) and SHELL_SCRIPT_REF.search(text):
        notes.append("(c) A pipeline or ops script may have changed: add a changelog entry.")
    if SHELL_BACKUP_WRITE.search(text):
        notes.append("(b) WARNING: this command writes over a *.bak* or backup_*.json file. "
                     "Backups must stay as written.")
    return notes


def check(payload):
    """Return a list of advisory notes (empty = nothing to say)."""
    if not isinstance(payload, dict):
        return []
    tool = str(payload.get("tool_name") or "")
    ti = payload.get("tool_input") or {}
    if not isinstance(ti, dict):
        return []
    if tool.endswith(SHELL_TOOLS) or tool in ("Bash", "PowerShell"):
        return shell_notes(ti)
    return file_notes(tool, ti, payload.get("tool_response"))


def main():
    timer = threading.Timer(5.0, lambda: os._exit(0))  # fail open if anything hangs
    timer.daemon = True
    timer.start()
    try:
        notes = check(json.loads(sys.stdin.read() or "null"))
        if notes:
            msg = "storefront-ops write check: " + " ".join(notes)
            print(json.dumps({"systemMessage": msg, "hookSpecificOutput": {
                "hookEventName": "PostToolUse", "additionalContext": msg}}))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
