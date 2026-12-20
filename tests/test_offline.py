import errno
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.cli import ROOT, run_cli, run_python


AUDIT_CLI = """
import os
import runpy
import sys

def audit(event, args):
    if event.startswith("socket.") or event in ("subprocess.Popen", "os.system",
                                                 "os.remove", "os.rename", "os.mkdir", "os.rmdir"):
        raise AssertionError(event)
    if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
        raise AssertionError("file write")

sys.addaudithook(audit)
runpy.run_module("pa", run_name="__main__")
"""


class OfflineExamples(unittest.TestCase):
    def test_examples_need_no_network_external_commands_or_writes(self):
        for command in ("check", "reconcile"):
            with self.subTest(command=command):
                result = run_python("-c", AUDIT_CLI, command, "--input",
                                    f"examples/{command}.json", "--json")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["status"], "complete")

    def test_inputs_with_hard_links_outside_the_working_directory_are_rejected(self):
        for command in ("check", "reconcile"):
            with self.subTest(command=command), TemporaryDirectory() as tmp:
                trusted = Path(tmp) / "trusted-inputs"
                trusted.mkdir()
                source = Path(tmp) / "outside.json"
                source.write_bytes((ROOT / "examples" / f"{command}.json").read_bytes())
                request = trusted / "private-request.json"
                request.write_bytes(source.read_bytes())
                args = command, "--input", request.name, "--json"
                regular = run_cli(*args, cwd=trusted)
                self.assertEqual(regular.returncode, 0, regular.stderr)
                self.assertEqual(json.loads(regular.stdout)["status"], "complete")

                request.unlink()
                try:
                    request.hardlink_to(source)
                except NotImplementedError:
                    self.skipTest("Hard links unavailable on this platform")
                except OSError as exc:
                    if exc.errno in (errno.ENOSYS, errno.ENOTSUP) or getattr(exc, "winerror", None) in (1, 50):
                        self.skipTest("Hard links unavailable on this filesystem")
                    raise

                result = run_cli(*args, cwd=trusted)
                self.assertEqual(result.returncode, 3, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["status"], "rejected")
                self.assertEqual(set(report), {"version", "status", "error"})
                for name in (source.name, request.name, trusted.name, trusted.parent.name):
                    self.assertNotIn(name, result.stdout + result.stderr)
