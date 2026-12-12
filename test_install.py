"""Run the public installer and invoke the generated commands in a temporary home."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import tomllib
except ImportError:
    tomllib = None

INSTALLER = Path(__file__).resolve().with_name("install.py")


class InstallTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Bridge's demo (α) ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / ".privatebridge"
        self.work = self.root / "workspace"

    def invoke(self, cmd, fail=False, data=b""):
        result = subprocess.run(
            cmd,
            input=data,
            env=dict(os.environ, HOME=str(self.home)),
            cwd=self.home,
            check=False,
            capture_output=True,
            timeout=10,
        )
        if fail:
            self.assertNotEqual(result.returncode, 0)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def install(self, *options, fail=False):
        return self.invoke([sys.executable, "-I", str(INSTALLER), *options], fail=fail)

    def bridge(self, *args, **kwargs):
        return json.loads(
            self.invoke([sys.executable, "-I", str(self.root / "bridge.py"), *args], **kwargs)
        )

    def test_default_and_repeat_install(self):
        self.install()
        self.assertEqual(list(self.home.iterdir()), [self.root])
        self.assertFalse((self.work / ".claude").exists())
        self.assertFalse((self.work / ".codex" / "hooks.json").exists())
        self.assertFalse(self.bridge("claude", "status")["data"]["enabled"])
        self.assertFalse((self.root / "state" / "mail.sqlite3").exists())
        self.assertTrue(self.bridge("start")["enabled"])
        self.bridge("claude", "send_note", data=b'{"id":"hello","task":"demo","text":"A test."}')
        self.install("--notices", fail=True)
        self.assertFalse((self.work / ".claude").exists())
        self.assertEqual(self.bridge("codex", "status")["data"]["pending"], 1)

    def test_existing_directory_and_symlink_are_untouched(self):
        existing = self.home / "existing"
        existing.mkdir()
        self.root.symlink_to(existing, target_is_directory=True)
        self.install("--notices", fail=True)
        self.assertEqual(list(existing.iterdir()), [])
        self.assertTrue(self.root.is_symlink())
        self.install("--path", str(existing), fail=True)
        self.install("--path", str(self.home / "$HOME"), fail=True)
        self.assertFalse((self.home / "$HOME").exists())

    def test_custom_path(self):
        target = self.home / "custom"
        self.install("--path", str(target))
        self.assertFalse(self.root.exists())
        self.assertTrue((target / "workspace" / ".mcp.json").is_file())

    def test_configs_and_permissions(self):
        self.install("--notices")
        for path in [self.root, *self.root.rglob("*")]:
            self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)
        claude = json.loads((self.work / ".mcp.json").read_bytes())
        self.assertEqual(claude, self.bridge("claude", "config"))
        toml = (self.work / ".codex" / "config.toml").read_text(encoding="utf-8")
        if tomllib:
            codex = tomllib.loads(toml)["mcp_servers"]["private_bridge"]
        else:
            codex = {
                k: json.loads(v)
                for k, v in (line.split(" = ", 1) for line in toml.splitlines()[1:])
            }
        self.assertEqual(
            codex,
            {
                "command": sys.executable,
                "args": ["-I", str(self.root / "bridge.py"), "codex", "stdio"],
            },
        )
        self.bridge("start")
        for sender, role, settings in [
            ("claude", "codex", ".codex/hooks.json"),
            ("codex", "claude", ".claude/settings.local.json"),
        ]:
            hook = json.loads((self.work / settings).read_bytes())
            command = hook["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
            cli = [sys.executable, "-I", str(self.root / "notice.py")]
            self.assertEqual(hook, json.loads(self.invoke(cli + ["config", role])))
            self.assertEqual(shlex.split(command), cli + ["hook", role])
            payload = {"id": "demo-" + role, "task": "sample", "text": "private test content"}
            self.bridge(sender, "send_note", data=json.dumps(payload).encode())
            output = self.invoke(shlex.split(command), data=b'{"prompt":"irrelevant"}')
            self.assertIn(b"unread count 1", output)
            self.assertNotIn(b"private test", output)
            self.assertNotIn(b"irrelevant", output)
            self.assertFalse(self.invoke(shlex.split(command)))
            self.assertEqual(self.bridge(role, "status")["data"]["pending"], 1)
        self.assertFalse(self.bridge("stop")["enabled"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
