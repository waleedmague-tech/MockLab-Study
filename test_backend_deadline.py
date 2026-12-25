"""No installed model required. A loopback stub simulates an incomplete HTTP response."""
import json
import socket
import threading
import time
import unittest
from unittest.mock import patch

from backend import CANDIDATES, InferenceDeadline, LocalAI, Stopped


class Deadlines(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.ai = LocalAI(self.stop)

    def chat(self):
        return self.ai.chat(CANDIDATES[0], "stub", {})

    def test_late_response_rejected_and_budget_restored(self):
        clock = [10.]
        def respond(endpoint, data):
            clock[0] += 2
            return {"message": {"content": "{}"}}
        with patch("backend.time.monotonic", side_effect=lambda: clock[0]), \
                patch.object(self.ai, "request", side_effect=respond) as request:
            with self.assertRaises(InferenceDeadline), self.ai.deadline(11):
                self.chat()
            self.assertEqual(request.call_count, 1)
            self.assertEqual(request.call_args.args[1]["keep_alive"], "10m")
            self.assertFalse(self.stop.is_set())
            self.assertEqual(self.chat(), {})
            self.assertNotIn("keep_alive", request.call_args.args[1])

    def test_nested_deadline_and_no_time_for_retry(self):
        with patch("backend.time.monotonic", return_value=10.), \
                patch.object(self.ai, "request", side_effect=OSError) as request:
            with self.ai.deadline(10.4):
                with self.assertRaises(InferenceDeadline), self.ai.deadline(10.01):
                    self.chat()
                request.assert_not_called()
                with self.assertRaises(InferenceDeadline), self.ai.deadline(20):
                    self.chat()
                request.assert_called_once()
                self.assertAlmostEqual(self.ai._remaining(), .4)
            self.assertIsNone(self.ai._remaining())
            self.stop.set()
            with self.assertRaises(Stopped), self.ai.deadline(0):
                self.chat()

    def test_abort_partial_response(self):
        # Keep sending a byte before any individual socket read could time out.
        # A working deadline must close the connection and unblock this peer.
        ended = threading.Event()
        connected = threading.Event()
        def peer():
            try:
                with server.accept()[0] as client:
                    client.settimeout(2)
                    data = b""
                    while b"\r\n\r\n" not in data:
                        part = client.recv(4096)
                        if not part:
                            return
                        data += part
                    connected.set()
                    client.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n{")
                    for _ in range(100):
                        client.sendall(b" ")
                        time.sleep(.02)
            except OSError:
                ended.set()

        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            server.settimeout(2)
            self.ai.port = server.getsockname()[1]
            thread = threading.Thread(target=peer, daemon=True)
            thread.start()
            started = time.monotonic()
            with self.assertRaises(InferenceDeadline), self.ai.deadline(started + .25):
                self.chat()
            self.assertLess(time.monotonic() - started, 1.5)
            self.assertTrue(connected.is_set())
            self.assertTrue(ended.wait(1))
            thread.join(1)
            self.assertFalse(thread.is_alive())
            self.assertFalse(self.stop.is_set())
            self.assertEqual(self.ai.calls, 1)

    def test_generate_timeout_and_ordinary_requests(self):
        self.ai.port = 12345
        with patch("backend.http.client.HTTPConnection") as factory:
            client = factory.return_value
            client.getresponse.side_effect = TimeoutError
            with self.assertRaises(InferenceDeadline), self.ai.deadline(time.monotonic() + 2):
                self.ai.request("generate", {"stream": False})
            self.assertLessEqual(factory.call_args.kwargs["timeout"], 2)
            client.close.assert_called_once()
            client.getresponse.side_effect = None
            response = client.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({"models": []}).encode()
            with self.ai.deadline(time.monotonic() + 2):
                self.assertEqual(self.ai.installed(), [])
            self.assertEqual(factory.call_args.kwargs["timeout"], 300)
            response.close.assert_called_once()
