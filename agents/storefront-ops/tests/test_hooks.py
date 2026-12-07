"""Feeds sample hook JSON to both hooks, in-process and through stdin.

Run from the repo root:
    python -m unittest discover -s agents/storefront-ops/tests
"""
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "hooks"


def load(name):
    spec = importlib.util.spec_from_file_location(name, HOOKS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_stdin(script, payload):
    """Run a hook as Claude Code does: JSON on stdin, JSON (or nothing) on stdout."""
    p = subprocess.run([sys.executable, "-I", str(HOOKS / f"{script}.py")],
                       input=json.dumps(payload), capture_output=True, text=True, timeout=15)
    return p.returncode, p.stdout.strip()


def shell(cmd, tool="Bash"):
    return {"tool_name": tool, "tool_input": {"command": cmd}}


class WriteCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load("write_check")

    def test_publish_attempt_is_flagged(self):
        cmd = ("curl -X PUT https://api.marketplace.example/listings/123 "
               "-d '{\"state\": \"active\"}'")
        notes = self.m.check(shell(cmd))
        self.assertTrue(any(n.startswith("(a)") for n in notes), notes)

    def test_draft_write_only_reminds_changelog(self):
        cmd = ("curl -X POST https://api.marketplace.example/listings "
               "-d '{\"state\": \"draft\"}'")
        notes = self.m.check(shell(cmd))
        self.assertFalse(any(n.startswith("(a)") for n in notes), notes)
        self.assertTrue(any(n.startswith("(c)") for n in notes), notes)

    def test_read_call_is_silent(self):
        self.assertEqual(self.m.check(shell(
            "curl https://api.marketplace.example/listings/123")), [])

    def test_backup_overwrite_is_flagged(self):
        payload = {"tool_name": "Write",
                   "tool_input": {"file_path": "cache/backup_item_20260101-0900.json"},
                   "tool_response": {"type": "update"}}
        self.assertTrue(any(n.startswith("(b)") for n in self.m.check(payload)))

    def test_new_backup_is_fine(self):
        payload = {"tool_name": "Write",
                   "tool_input": {"file_path": "cache/backup_item_20260101-0900.json"},
                   "tool_response": {"type": "create"}}
        self.assertEqual(self.m.check(payload), [])

    def test_shell_backup_overwrite_is_flagged(self):
        notes = self.m.check(shell("cp new.json cache/backup_item_20260101-0900.json"))
        self.assertTrue(any(n.startswith("(b)") for n in notes), notes)

    def test_script_change_asks_for_changelog(self):
        payload = {"tool_name": "Edit", "tool_input": {"file_path": "stack/pipelines/build.py"}}
        self.assertTrue(any(n.startswith("(c)") for n in self.m.check(payload)))

    def test_unrelated_edit_is_silent(self):
        payload = {"tool_name": "Edit", "tool_input": {"file_path": "notes/todo.txt"}}
        self.assertEqual(self.m.check(payload), [])

    def test_garbage_input_is_silent(self):
        for bad in (None, [], "x", {"tool_name": "Bash", "tool_input": "x"}):
            self.assertEqual(self.m.check(bad), [])

    def test_stdin_contract(self):
        cmd = "curl -X PATCH https://api.marketplace.example/listings/1 -d '{\"status\":\"published\"}'"
        code, out = run_stdin("write_check", shell(cmd))
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertIn("STOP-CHECK", data["systemMessage"])
        self.assertEqual(data["hookSpecificOutput"]["hookEventName"], "PostToolUse")

    def test_stdin_silent_and_exit_zero_on_noise(self):
        self.assertEqual(run_stdin("write_check", shell("ls -la")), (0, ""))
        p = subprocess.run([sys.executable, "-I", str(HOOKS / "write_check.py")],
                           input="not json", capture_output=True, text=True, timeout=15)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, ""))


class ScoutGuard(unittest.TestCase):
    ALLOWED = 'docker exec -w /app worker python /app/market_comps.py --keywords "weekly planner" --limit 20'

    @classmethod
    def setUpClass(cls):
        cls.m = load("scout_guard")

    def payload(self, cmd, agent="market-scout"):
        return {"agent_type": agent, "tool_name": "Bash", "tool_input": {"command": cmd}}

    def test_allowed_command_passes(self):
        self.assertIsNone(self.m.decide(self.payload(self.ALLOWED)))
        self.assertIsNone(self.m.decide(self.payload(
            'docker exec -w /app worker python /app/market_comps.py --keywords "habit tracker"')))

    def test_other_commands_denied(self):
        for cmd in ("ls /", "cat /etc/passwd", "docker exec worker sh",
                    self.ALLOWED + "; rm -rf /",
                    self.ALLOWED + " && curl http://example.com",
                    'docker exec -w /app worker python /app/market_comps.py --keywords "a$(id)"',
                    'docker exec -w /app worker python /app/market_comps.py --keywords "a" --limit 500'):
            self.assertIsNotNone(self.m.decide(self.payload(cmd)), cmd)

    def test_namespaced_agent_name_is_guarded(self):
        self.assertIsNotNone(self.m.decide(self.payload("ls", "storefront-ops:market-scout")))

    def test_other_callers_pass_through(self):
        self.assertIsNone(self.m.decide(self.payload("ls", "store-writer")))
        self.assertIsNone(self.m.decide({"tool_input": {"command": "ls"}}))

    def test_missing_command_denied_for_scout(self):
        self.assertIsNotNone(self.m.decide({"agent_type": "market-scout", "tool_input": {}}))

    def test_stdin_contract(self):
        code, out = run_stdin("scout_guard", self.payload("rm -rf /"))
        self.assertEqual(code, 0)
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["permissionDecision"], "deny")
        self.assertEqual(run_stdin("scout_guard", self.payload(self.ALLOWED)), (0, ""))
        self.assertEqual(run_stdin("scout_guard", self.payload("ls", "store-writer")), (0, ""))


if __name__ == "__main__":
    unittest.main()
