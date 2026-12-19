import json
import unittest

from tests.cli import run_python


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
