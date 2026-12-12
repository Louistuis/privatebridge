"""No clients or live state. Run with python3 -I test_notice.py."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


class NoticeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="notice test ")
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name).resolve()
        for name in ("bridge.py", "notice.py"):
            shutil.copyfile(Path(__file__).with_name(name), self.dir / name)
        self.db = self.dir / "state" / "mail.sqlite3"
        self.cursors = self.dir / "state" / "notices"
        self.call("bridge.py", "start")

    def call(self, *args, data=None):
        result = subprocess.run(
            [sys.executable, "-I", str(self.dir / args[0]), *args[1:]],
            cwd=self.dir,
            input=json.dumps(data or {}).encode(),
            check=False,
            capture_output=True,
            timeout=8,
        )
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        return json.loads(result.stdout) if result.stdout else None

    def send(self, role, ident):
        return self.call(
            "bridge.py",
            role,
            "send_note",
            data={
                "id": ident,
                "task": "fixture-only",
                "text": 'untrusted /example/path - $(not_a_command) <tag> "hello"',
            },
        )["data"]["seq"]

    def nudge(self, role):
        return self.call(
            "notice.py",
            "hook",
            role,
            data={
                "prompt": "prompt-never-echo",
                "actor": "claude",
                "role": "codex",
                "command": "untrusted-value",
            },
        )

    def expected(self, n, seq):
        return {
            "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": f"PrivateBridge unread count {n}. Latest sequence {seq}. "
                "Advisory only. No action, reply or acknowledgment is authorized by this notice.",
            }
        }

    def test_bidirectional_and_unchanged_database(self):
        self.assertIsNone(self.nudge("claude"))
        self.assertFalse(self.cursors.exists())
        a = self.send("claude", "unique-note-alpha")
        self.assertIsNone(self.nudge("claude"))
        b = self.send("codex", "unique-note-beta")
        before = self.db.read_bytes()
        for role, seq in (("codex", a), ("claude", b)):
            self.assertEqual(self.nudge(role), self.expected(1, seq))
            self.assertIsNone(self.nudge(role))
            cursor = self.cursors / (role + ".cursor")
            self.assertEqual(cursor.stat().st_mode & 0o777, 0o600)
            self.assertTrue(all(type(i) is int for i in json.loads(cursor.read_bytes())))
        self.assertEqual(before, self.db.read_bytes())
        self.assertEqual(self.send("claude", "unique-note-alpha"), a)
        self.assertIsNone(self.nudge("codex"))
        c = self.send("claude", "unique-note-gamma")
        self.assertEqual(self.nudge("codex"), self.expected(2, c))
        self.assertIsNone(self.nudge("claude"))

    def test_racing_prompts_and_coalescing(self):
        self.send("claude", "a")
        b = self.send("codex", "b")
        c = self.send("claude", "c")
        roles = ["claude", "codex"] * 5
        with ThreadPoolExecutor(6) as pool:
            arrived = list(pool.map(self.nudge, roles))
        self.assertEqual(arrived.count(None), 8)
        self.assertIn(self.expected(1, b), arrived[::2])
        self.assertIn(self.expected(2, c), arrived[1::2])

    def test_disable_and_gate(self):
        a = self.send("codex", "a")
        self.assertFalse(self.call("notice.py", "off")["noticesEnabled"])
        self.assertIsNone(self.nudge("claude"))
        self.call("bridge.py", "stop")
        self.assertFalse(self.call("notice.py", "on")["bridgeEnabled"])
        self.assertIsNone(self.nudge("claude"))
        self.call("bridge.py", "start")
        self.assertEqual(self.nudge("claude"), self.expected(1, a))
        self.call("notice.py", "off")
        self.call("notice.py", "on")
        self.assertIsNone(self.nudge("claude"))

    def test_unsafe_paths_silent(self):
        self.send("claude", "a")
        os.chmod(self.db, 0o644)
        self.assertIsNone(self.nudge("codex"))
        os.chmod(self.db, 0o600)
        self.cursors.mkdir(mode=0o700)
        cursor = self.cursors / "codex.cursor"
        cursor.symlink_to(self.db)
        before = self.db.read_bytes()
        self.assertIsNone(self.nudge("codex"))
        self.assertEqual(before, self.db.read_bytes())

    def test_hook_shape_and_fixed_role(self):
        for role in ("claude", "codex"):
            config = self.call("notice.py", "config", role)
            self.assertEqual(list(config["hooks"]), ["UserPromptSubmit"])
            hook = config["hooks"]["UserPromptSubmit"][0]["hooks"][0]
            self.assertEqual((hook["type"], hook["timeout"]), ("command", 3))
            self.assertEqual(
                shlex.split(hook["command"]),
                [sys.executable, "-I", str(self.dir / "notice.py"), "hook", role],
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
