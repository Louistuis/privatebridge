"""Offline tests. Copy the server into a new private directory for each run."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


class BridgeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        dest = self.root / "bridge.py"
        shutil.copyfile(Path(__file__).with_name("bridge.py"), dest)
        self.cmd = [sys.executable, "-I", str(dest)]
        self.assertFalse(self.cli("status")["enabled"])
        self.assertTrue(self.cli("start")["enabled"])

    def cli(self, *args, data=None, fail=False):
        raw = data if type(data) is bytes else json.dumps(data or {}).encode()
        proc = subprocess.run(
            self.cmd + list(args), input=raw, check=False, capture_output=True, timeout=10
        )
        if fail:
            self.assertNotEqual(proc.returncode, 0)
            return
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def client(self, role):
        p = subprocess.Popen(
            self.cmd + [role, "stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )

        def stop():
            p.stdin.close()
            p.wait(timeout=5)
            p.stdout.close()

        self.addCleanup(stop)

        def rpc(method, params, reqid=1):
            frame = {"jsonrpc": "2.0", "method": method, "params": params}
            if reqid is not None:
                frame["id"] = reqid
            p.stdin.write(json.dumps(frame).encode() + b"\n")
            p.stdin.flush()
            if reqid is not None:
                resp = json.loads(p.stdout.readline())
                self.assertEqual(resp["id"], reqid)
                return resp

        self.assertIn("error", rpc("tools/call", {"name": "inbox"}))
        self.assertIn(
            "result",
            rpc(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "fixture", "version": "1"},
                },
            ),
        )
        rpc("notifications/initialized", {}, None)
        names = {t["name"] for t in rpc("tools/list", {})["result"]["tools"]}
        self.assertEqual(
            names, {"claim", "set_status", "tasks", "status", "inbox", "send_note", "ack", "outbox"}
        )
        self.assertIn("error", rpc("resources/read", {}))

        def call(name, bad=False, **kw):
            out = rpc("tools/call", {"name": name, "arguments": kw}, 9)["result"]
            self.assertEqual(out.get("isError", False), bad, out)
            if not bad:
                body = json.loads(out["content"][0]["text"])
                self.assertIn("Untrusted", body["notice"])
                return body["data"]

        return call

    def test_stdio_roundtrip(self):
        first, second = self.client("codex"), self.client("claude")
        self.cli("codex", "stdio", fail=True)
        for n, (sender, receiver) in enumerate([(first, second), (second, first)]):
            ident = "fixture-" + str(n)
            note = {"id": ident, "task": "demo", "text": "inert fixture " + str(n)}
            self.assertFalse(sender("send_note", **note)["duplicate"])
            self.assertTrue(sender("send_note", **note)["duplicate"])
            sender("send_note", bad=True, **dict(note, text="changed"))
            sender("ack", bad=True, id=ident)
            self.assertEqual(sender("inbox")["untrusted_notes"], [])
            inbox = receiver("inbox")["untrusted_notes"]
            self.assertEqual(len(inbox), 1)
            self.assertEqual(inbox[0]["text"], note["text"])
            self.assertFalse(receiver("ack", id=ident)["duplicate"])
            self.assertTrue(receiver("ack", id=ident)["duplicate"])
            self.assertTrue(sender("outbox")["receipts"][0]["acked"])
            self.assertTrue(sender("send_note", **note)["duplicate"])
            self.assertEqual(receiver("inbox")["untrusted_notes"], [])
        self.assertNotIn("inert fixture", json.dumps(self.cli("audit")))
        first("start", bad=True)
        self.cli("stop")
        first("send_note", bad=True, **note)
        second("inbox", bad=True)
        self.assertFalse(first("status")["enabled"])

    def test_lock_race_and_handoff(self):
        def claim(role):
            return subprocess.run(
                self.cmd + [role, "claim"],
                input=b'{"task":"alpha"}',
                check=False,
                capture_output=True,
                timeout=10,
            ).returncode

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(claim, ["claude", "codex"])), [0, 1])
        task = self.cli("codex", "tasks")["data"][0]
        owner = task["owner"]
        peer = "codex" if owner == "claude" else "claude"
        self.cli(peer, "set_status", data={"task": "alpha", "state": "done"}, fail=True)
        for s in ["blocked", "released"]:
            self.cli(owner, "set_status", data={"task": "alpha", "state": s})
        self.cli(peer, "claim", data={"task": "alpha"})
        self.cli(peer, "set_status", data={"task": "alpha", "state": "done"})
        self.cli(owner, "claim", data={"task": "alpha"}, fail=True)

    def test_validation_and_privacy(self):
        note = {"id": "one", "task": "a", "text": "λ" * 2048}
        self.cli("claude", "send_note", data=note)
        for invalid in [
            dict(note, id="../no"),
            dict(note, id="two", text="λ" * 2049),
            dict(note, text="x\x00"),
            dict(note, actor="codex"),
            dict(note, task=2),
            b'{"id":"a","id":"b","task":"a","text":"b"}',
            b" " * 65537,
        ]:
            self.cli("claude", "send_note", data=invalid, fail=True)
        self.cli("other", "inbox", fail=True)
        self.cli("codex", "inbox", data={"after": True}, fail=True)
        self.cli("stop")
        self.cli("codex", "inbox", fail=True)
        self.cli("start")
        self.assertEqual(len(self.cli("codex", "inbox")["data"]["untrusted_notes"]), 1)
        db = self.root / "state" / "mail.sqlite3"
        self.assertEqual(db.stat().st_mode & 0o777, 0o600)
        os.chmod(db, 0o644)
        self.cli("status", fail=True)
        db.rename(db.with_suffix(".bak"))
        db.symlink_to(db.with_suffix(".bak"))
        self.cli("status", fail=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
