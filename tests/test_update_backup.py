"""Run update.sh's backup helpers in a temporary directory."""
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def bash_function(script, name):
    start = script.index(name + "() {")
    return script[start:script.index("\n}\n", start) + 3]


class BackupTest(unittest.TestCase):
    def test_retry_reuses_backup_and_old_ones_are_pruned(self):
        with open(os.path.join(ROOT, "update.sh"), encoding="utf-8") as fh:
            script = fh.read().replace("\r\n", "\n")
        with tempfile.TemporaryDirectory() as tmp:
            shell = (
                "ok() { :; }; warn() { :; }; err() { :; }\n"
                + bash_function(script, "backup_code")
                + bash_function(script, "prune_backups")
                + f"BACKUP_ROOT={tmp}; BACKUP_KEEP=2; mkdir {tmp}/src; cd {tmp}/src\n"
                "echo a > a.py\n"
                "backup_code aaaaaaa; sleep 1.1; backup_code aaaaaaa\n"
                f"ls -d {tmp}/mmdvm-push-backup-* | wc -l\n"
                "echo b > a.py; backup_code bbbbbbb; sleep 1.1; echo c > a.py; backup_code ccccccc\n"
                "prune_backups\n"
                f"ls -d {tmp}/mmdvm-push-backup-* | sed 's/.*-//'\n")
            run = subprocess.run(["bash", "-c", shell], capture_output=True,
                                 text=True, timeout=30)
        self.assertEqual(run.stdout.split(), ["1", "bbbbbbb", "ccccccc"], run.stderr)
