"""--effort: claude's flag for one session (never /effort, which saves the user's default). How it goes
into the launch templates ({claude_args}, or appended to one without it), how valet reads it back from
a running Claude, and how a parked card carries it to fresh and resume.

    python3 -m unittest discover -s tests
"""

import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ["XDG_DATA_HOME"] = TMP
os.environ["HERDR_VALET_CONFIG"] = str(Path(TMP) / "missing.toml")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
valet = importlib.import_module("valet")

PROJ = Path(TMP) / "claude" / "projects" / "-home-x-proj"


class Fill(unittest.TestCase):
    def test_without_effort_the_command_is_what_it_was(self):
        for t in ("claude --resume {session_id}", "code resume {session_id}", "claude --resume {session_id} {claude_args}"):
            self.assertEqual(valet.fill(t, {"session_id": "s1"}).rstrip(), t.format(session_id="s1", claude_args="").rstrip())

    def test_placeholder(self):
        self.assertEqual(valet.fill("code launch {path} -- {claude_args}", {"path": "/a b"}, "high"),
                         "code launch '/a b' -- --effort high")

    def test_claude_template_without_placeholder_gets_it_at_the_end(self):
        self.assertEqual(valet.fill("claude --model {model} {prompt}", {"model": "opus", "prompt": "hi there"}, "max"),
                         "claude --model opus 'hi there' --effort max")
        self.assertEqual(valet.fill("FOO=1 /usr/bin/claude --resume {session_id}", {"session_id": "s"}, "low"),
                         "FOO=1 /usr/bin/claude --resume s --effort low")

    def test_launcher_template_without_placeholder_gets_it_after_dashdash(self):
        self.assertEqual(valet.fill("code launch {path} --model {model}", {"path": "/p", "model": ""}, "xhigh"),
                         "code launch /p --model '' -- --effort xhigh")

    def test_rejects_unknown_levels(self):
        self.assertEqual(valet.check_effort(""), "")
        self.assertEqual(valet.check_effort("high"), "high")
        with self.assertRaises(ValueError):
            valet.check_effort("hgih")

    def test_defaults_carry_the_placeholder(self):
        for k in ("resume_command", "continue_command", "fork_command"):
            self.assertIn("{claude_args}", valet.DEFAULTS[k])


class FromTheProcess(unittest.TestCase):
    def test_effort_in_a_command_line(self):
        self.assertEqual(valet._effort_in(["--model", "opus", "--effort", "high", "a prompt"]), "high")
        self.assertEqual(valet._effort_in(["--effort=max"]), "max")
        self.assertEqual(valet._effort_in(["--resume", "s1"]), "")
        self.assertEqual(valet._effort_in(["--effort", "bogus"]), "")
        self.assertEqual(valet._effort_in(["--", "--effort", "high"]), "")

    def test_effort_of_reads_proc(self):
        import subprocess
        p = subprocess.Popen(["sh", "-c", "sleep 5", "sh", "--effort", "high"])
        for _ in range(100):  # until the exec: before it, /proc shows this runner's command line
            if b"sleep 5" in Path(f"/proc/{p.pid}/cmdline").read_bytes():
                break
            import time
            time.sleep(0.01)
        saved = valet.session_owners
        try:
            valet.session_owners = lambda sid: [p.pid]
            self.assertEqual(valet.effort_of("s1"), "high")
            valet.session_owners = lambda sid: [os.getpid()]
            self.assertEqual(valet.effort_of("s1"), "")  # this test runner has no --effort
        finally:
            valet.session_owners = saved
            p.kill()
            p.wait()


class CardCarriesIt(unittest.TestCase):
    def setUp(self):
        PROJ.mkdir(parents=True, exist_ok=True)
        (PROJ / "e1.jsonl").write_text(json.dumps({"sessionId": "e1", "type": "user", "cwd": TMP,
                                                   "message": {"role": "user", "content": "hola"}}) + "\n")
        valet.card_path("e1").parent.mkdir(parents=True, exist_ok=True)
        valet.card_path("e1").write_text(json.dumps({"session_id": "e1", "label": "proj", "cwd": TMP, "model": "",
                                                     "profile": "", "summary": "Title: Algo", "effort": "high"}))
        self.ran = []
        self.saved = (dict(valet.CONF), valet.herdr_running, valet.open_in_herdr, valet.mark_resumed,
                      valet.CONFIG_DIRS, valet.session_owners)
        valet.CONFIG_DIRS = [PROJ.parent.parent]
        valet.CONF.update(continue_command="claude {prompt}", resume_command="code resume {session_id}")
        valet.herdr_running = lambda: True
        valet.open_in_herdr = lambda c, cmd: self.ran.append(cmd) or "w1"
        valet.mark_resumed = lambda *a, **k: None
        valet.session_owners = lambda sid: []

    def tearDown(self):
        conf, valet.herdr_running, valet.open_in_herdr, valet.mark_resumed, valet.CONFIG_DIRS, valet.session_owners = self.saved
        valet.CONF.clear()
        valet.CONF.update(conf)

    def test_fresh_keeps_the_cards_effort_or_takes_another(self):
        valet.start_fresh("e1")
        self.assertTrue(self.ran[-1].endswith(" --effort high"), self.ran[-1])
        valet.start_fresh("e1", effort="low")
        self.assertTrue(self.ran[-1].endswith(" --effort low"), self.ran[-1])

    def test_resume_keeps_it_through_a_launcher(self):
        valet.resume_in_herdr("e1")
        self.assertEqual(self.ran[-1], "code resume e1 -- --effort high")
        valet.resume_in_herdr("e1", effort="max")
        self.assertEqual(self.ran[-1], "code resume e1 -- --effort max")


if __name__ == "__main__":
    unittest.main()
