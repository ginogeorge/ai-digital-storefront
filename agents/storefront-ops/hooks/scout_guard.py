"""PreToolUse guard: the market-scout agent may run exactly one read-only command.

Reads the hook JSON on stdin. Acts only when the caller is the market-scout subagent
(payload "agent_type"); the main session and every other agent pass through untouched.
Deny = JSON permissionDecision on stdout, exit 0. Malformed input -> allow (fail open;
the scout's tool list is the first line of defence, this hook is the second).

The one allowed command (a read-only wrapper around your marketplace search API):
  docker exec -w /app worker python /app/market_comps.py --keywords "<text>" [--limit N]
"""
import json
import re
import sys

SCOUT = {"market-scout", "storefront-ops:market-scout"}
COMMAND_RE = re.compile(
    r"docker exec -w /app worker python /app/market_comps\.py"
    r" --keywords \"[A-Za-z0-9 '-]{1,80}\"( --limit [0-9]{1,3})?")


def decide(payload):
    """Return None to allow, or a reason string to deny."""
    if not isinstance(payload, dict) or payload.get("agent_type") not in SCOUT:
        return None
    ti = payload.get("tool_input") or {}
    cmd = ti.get("command") if isinstance(ti, dict) else None
    if not isinstance(cmd, str) or not COMMAND_RE.fullmatch(cmd):
        return ("market-scout may only run: docker exec -w /app worker python /app/market_comps.py "
                "--keywords \"<letters digits space ' ->\" [--limit N]")
    m = re.search(r"--limit ([0-9]+)", cmd)
    if m and not 1 <= int(m.group(1)) <= 100:
        return "--limit must be 1-100"
    return None


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    reason = decide(payload)
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                          "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
