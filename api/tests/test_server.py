"""Tests for the HTTP layer, against a local server with fake data sources and fake actions."""

import http.client
import json
import threading
import unittest

from streamy_api import server


class ServerTest(unittest.TestCase):
    def start(self, endpoints=None, actions=None):
        httpd = server.make_server(("127.0.0.1", 0), endpoints or {}, actions or {})
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return httpd.server_address[1]

    def request(self, port, method, path):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        self.addCleanup(conn.close)
        conn.request(method, path)
        response = conn.getresponse()
        body = response.read()
        return response.status, response.getheader("Content-Type"), json.loads(body)


class Reads(ServerTest):
    def test_get_returns_the_endpoint_value_as_json(self):
        port = self.start(endpoints={"state": lambda: {"uptime_seconds": 12.5}})
        self.assertEqual(self.request(port, "GET", "/api/state"),
                         (200, "application/json", {"uptime_seconds": 12.5}))

    def test_unknown_path_gives_404(self):
        port = self.start(endpoints={"state": dict})
        for path in ("/api/nothing", "/", "/state", "/api/state/extra"):
            with self.subTest(path=path):
                self.assertEqual(self.request(port, "GET", path)[0], 404)

    def test_endpoint_that_fails_gives_500_with_the_error(self):
        def broken():
            raise OSError("no such file")
        port = self.start(endpoints={"state": broken})
        status, _, body = self.request(port, "GET", "/api/state")
        self.assertEqual(status, 500)
        self.assertIn("no such file", body["error"])

    def test_get_on_an_action_gives_405(self):
        port = self.start(actions={"reboot": lambda: None})
        self.assertEqual(self.request(port, "GET", "/api/reboot")[0], 405)

    def test_post_on_an_endpoint_gives_405(self):
        port = self.start(endpoints={"state": dict})
        self.assertEqual(self.request(port, "POST", "/api/state")[0], 405)


class Actions(ServerTest):
    def test_post_answers_202_before_the_action_runs_to_its_end(self):
        started, release = threading.Event(), threading.Event()

        def slow_reboot():
            started.set()
            release.wait(5)

        port = self.start(actions={"reboot": slow_reboot})
        status, _, body = self.request(port, "POST", "/api/reboot")
        self.assertEqual((status, body), (202, {"accepted": "reboot"}))
        self.assertTrue(started.wait(5))
        release.set()

    def test_unknown_action_gives_404_and_runs_nothing(self):
        ran = []
        port = self.start(actions={"reboot": lambda: ran.append("reboot")})
        self.assertEqual(self.request(port, "POST", "/api/explode")[0], 404)
        self.assertEqual(ran, [])


class Collect(unittest.TestCase):
    def test_one_failing_part_does_not_hide_the_others(self):
        def broken():
            raise RuntimeError("iw not found")
        self.assertEqual(server.collect({"load": lambda: [0.1, 0.2, 0.3], "wifi": broken}),
                         {"load": [0.1, 0.2, 0.3], "wifi": {"error": "iw not found"}})


if __name__ == "__main__":
    unittest.main()
