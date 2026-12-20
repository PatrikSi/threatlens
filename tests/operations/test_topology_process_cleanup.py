"""Real owned process-family shutdown regressions; no Docker or network access."""
from __future__ import annotations

import ctypes
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

OPERATIONS = Path(__file__).resolve().parents[2] / "scripts/operations"
sys.path.insert(0, str(OPERATIONS))
import qualification_runtime as runtime  # noqa: E402


class TopologyProcessCleanupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.directory = Path(self.temporary.name)
        self.topology = runtime.DisposableTopology(self.directory)
        self.docker = patch.object(self.topology, "docker", return_value="")
        self.docker.start()
        self.leaders = []
        self.children = []
        # Also reap orphans if testing an old/broken implementation. This outer
        # fixture protection is separate from the fresh-process setting test.
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.previous = ctypes.c_int()
        self.assertEqual(self.libc.prctl(37, ctypes.byref(self.previous), 0, 0, 0), 0)
        self.assertEqual(self.libc.prctl(36, 1, 0, 0, 0), 0)

    def tearDown(self):
        for pid, born in self.children:
            path = Path(f"/proc/{pid}/stat")
            if path.exists() and path.read_text().rsplit(")", 1)[1].split()[19] == born:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        for process in self.leaders:
            if process.returncode is None:
                process.kill()
            process.wait(timeout=5)
        for pid, _born in self.children:
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass
        for log in self.topology.logs:
            log.close()
        if getattr(self.topology, "_supervision_enabled", False):
            runtime._subreaper(False)
        self.assertEqual(self.libc.prctl(36, self.previous.value, 0, 0, 0), 0)
        self.docker.stop()
        self.temporary.cleanup()

    def family(self, *, parent_exits=False):
        child_file = self.directory / "child.pid"
        child = (
            "import os,signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); "
            f"open({str(child_file)!r},'w').write(str(os.getpid())); time.sleep(20)"
        )
        leader = (
            "import subprocess,sys,time; from pathlib import Path; "
            f"subprocess.Popen([sys.executable,'-c',{child!r}]); "
            f"p=Path({str(child_file)!r})\n"
            "while not p.exists(): time.sleep(.01)\n"
            + ("sys.exit(0)" if parent_exits else "time.sleep(20)")
        )
        process = self.topology.start("worker", [sys.executable, "-c", leader], {})
        self.leaders.append(process)
        deadline = time.monotonic() + 5
        while not child_file.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(child_file.exists(), "Owned child did not reach its ready barrier")
        pid = int(child_file.read_text())
        self.children.append((pid, Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]))
        return process, pid

    def test_parent_exit_cannot_hide_stubborn_child_or_kill_unowned_sibling(self):
        sibling = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(20)"], start_new_session=True)
        self.leaders.append(sibling)
        _leader, child = self.family()
        self.topology.close()
        self.assertFalse(Path(f"/proc/{child}").exists())
        self.assertIsNone(sibling.poll())
        self.assertEqual(self.topology.cleanup_result["status"], "passed")
        self.assertEqual(self.topology.cleanup_result["remaining_process_roles"], [])

    def test_memory_failure_keeps_exited_leader_owned_until_descendants_are_reaped(self):
        leader, child = self.family(parent_exits=True)
        deadline = time.monotonic() + 5
        while os.waitid(os.P_PID, leader.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.01)
        with self.assertRaisesRegex(RuntimeError, "Required qualification process worker exited"):
            self.topology.memory()
        self.topology.close()
        self.assertFalse(Path(f"/proc/{child}").exists())
        self.assertEqual(leader.returncode, 0)

    def test_process_cleanup_error_is_reported_with_remaining_role(self):
        self.topology.processes["synthetic"] = object()
        with patch.object(self.topology, "stop", side_effect=RuntimeError("ownership unavailable")), self.assertRaisesRegex(
            RuntimeError, "cleanup",
        ):
            self.topology.close()
        self.assertEqual(self.topology.cleanup_result["status"], "failed")
        self.assertEqual(self.topology.cleanup_result["errors"], ["process:synthetic"])
        self.assertEqual(self.topology.cleanup_result["remaining_process_roles"], ["synthetic"])

    def test_nested_supervision_restores_initial_state_in_a_fresh_process(self):
        script = f"""
import ctypes,sys,tempfile
from pathlib import Path
sys.path.insert(0,{str(OPERATIONS)!r})
from qualification_runtime import DisposableTopology
libc=ctypes.CDLL(None)
def setting():
    value=ctypes.c_int()
    assert libc.prctl(37,ctypes.byref(value),0,0,0)==0
    return value.value
assert setting()==0
with tempfile.TemporaryDirectory() as directory:
    first=DisposableTopology(Path(directory))
    second=DisposableTopology(Path(directory))
    first.docker=second.docker=lambda *a,**kw:''
    try:
        first.start('one',[sys.executable,'-c','import time;time.sleep(10)'],{{}})
        second.start('two',[sys.executable,'-c','import time;time.sleep(10)'],{{}})
        assert setting()==1
        first.close()
        assert setting()==1
    finally:
        second.close()
    assert setting()==0
"""
        result = subprocess.run([sys.executable, "-c", script], capture_output=True, timeout=20, check=False)
        self.assertEqual(result.returncode, 0, result.stderr.decode())


if __name__ == "__main__":
    unittest.main()
