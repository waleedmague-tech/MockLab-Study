"""Start/stop recovery with fake processes, HTTP clients and GPU counters."""
import subprocess
import threading
import time
import unittest
from unittest.mock import Mock, patch

import psutil

import backend
import resources


class ModelRecovery(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.ai = backend.LocalAI(self.stop)
        self.server = Mock(pid=12)
        self.server.poll.return_value = None
        self.enterContext(patch.object(backend, "EXE", Mock()))
        self.launch = self.enterContext(patch.object(backend.subprocess, "Popen", return_value=self.server))
        self.tree = self.enterContext(patch.object(backend.psutil, "Process")).return_value
        self.tree.children.return_value = []
        self.wait = self.enterContext(patch.object(backend.psutil, "wait_procs"))
        self.client = self.enterContext(patch("backend.http.client.HTTPConnection")).return_value

    def test_cancel_before_launch(self):
        self.stop.set()
        with self.assertRaises(backend.Stopped):
            with self.ai:
                self.fail("Cancelled startup succeeded")
        self.launch.assert_not_called()

    def test_watch_start_failure_still_stops_server(self):
        with patch.object(threading.Thread, "start", side_effect=RuntimeError("no threads")):
            with self.assertRaisesRegex(RuntimeError, "no threads"):
                self.ai.__enter__()
        self.server.terminate.assert_called_once()
        self.server.wait.assert_called_once()

    def test_process_lookup_failure_cannot_block_stop(self):
        self.ai.process = self.server
        self.tree.children.side_effect = psutil.AccessDenied(12)
        self.ai._shutdown()
        self.server.terminate.assert_called_once()
        self.server.wait.assert_called_once()

    def test_slow_children_and_process_wait_timeout(self):
        child = Mock()
        self.ai.process = self.server
        self.tree.children.return_value = [child]
        self.wait.side_effect = [([], [child]), ([child], [])]
        self.server.wait.side_effect = [subprocess.TimeoutExpired("server", 1), 0]
        self.ai._shutdown()
        self.server.kill.assert_called_once()
        child.terminate.assert_called_once()
        child.kill.assert_called_once()
        self.assertEqual(self.wait.call_count, 2)

    def test_stop_during_first_request_then_restart(self):
        response = self.client.getresponse.return_value
        response.status = 200
        broken = threading.Event()
        self.client.sock.shutdown.side_effect = lambda *_: broken.set()
        self.server.wait.side_effect = lambda **_: setattr(self.server.poll, "return_value", 0)

        def stall():
            self.stop.set()
            self.assertTrue(broken.wait(2), "Stop failed to interrupt blocked HTTP read")
            raise ConnectionResetError

        response.read.side_effect = stall
        with self.assertRaises(backend.Stopped):
            self.ai.__enter__()
        self.assertFalse(self.ai.watch.is_alive())
        self.assertFalse(self.ai._sockets)
        self.server.terminate.assert_called_once()
        self.client.close.assert_called_once()

        response.read.side_effect = None
        response.read.return_value = b'{"version":"stub"}'
        self.server.poll.return_value = None
        with backend.LocalAI(threading.Event()) as fresh:
            self.assertTrue(fresh.watch.is_alive())
        self.assertFalse(fresh.watch.is_alive())
        self.assertEqual(self.server.terminate.call_count, 2)

    def test_deadline_timer_failure_drops_socket(self):
        self.ai.port = 12345
        with patch.object(threading.Timer, "start", side_effect=RuntimeError("no timers")):
            with self.assertRaisesRegex(RuntimeError, "no timers"), self.ai.deadline(time.monotonic()+2):
                self.ai.request("generate", {"stream": False})
        self.assertFalse(self.ai._sockets)
        self.client.close.assert_called_once()


class SamplingRecovery(unittest.TestCase):
    def test_gpu_lookup_and_child_list_unavailable(self):
        with patch.object(resources, "hardware", return_value={}), \
                patch.object(resources, "psutil") as stats, patch.object(resources, "nv") as gpu:
            stats.Error = psutil.Error
            stats.Process.return_value.children.side_effect = psutil.AccessDenied(12)
            stats.Process.return_value.memory_info.return_value.rss = 3*resources.MiB
            stats.virtual_memory.return_value.used = 10*resources.MiB
            stats.cpu_percent.return_value = 5
            gpu.NVMLError = RuntimeError
            gpu.nvmlDeviceGetHandleByIndex.side_effect = RuntimeError()
            monitor = resources.Monitor()
            monitor.done = Mock()
            monitor.done.wait.side_effect = [False, True]
            monitor.sample()
            gpu.nvmlShutdown.assert_called_once()
            self.assertEqual(monitor.snapshot()["samples"], 1)
            self.assertEqual(monitor.snapshot()["mean_app_process_tree_rss_mib"], 3)
