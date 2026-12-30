"""What the tools say when CrossRef refuses, fails or does not answer.

Offline: requests runs for real against a small local server that stands in for
api.crossref.org.
"""

import http.server
import json
import pathlib
import socket
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from crossref_mcp_server import server  # noqa: E402

MAILTO = "someone@example.org"
CALLS = {
    "crossref_search": {"query": "open access"},
    "crossref_title_search": {"title": "open access"},
    "crossref_author_search": {"author": "Smith"},
    "crossref_doi_lookup": {"doi": "10.5555/sample"},
    "crossref_journal_search": {"query": "nature"},
    "crossref_journal_works": {"issn": "0028-0836"},
    "crossref_funder_search": {"query": "nsf"},
    "crossref_references": {"doi": "10.5555/sample"},
}


class FakeCrossRef(http.server.BaseHTTPRequestHandler):
    status, body = 200, "{}"
    promised = 0  # bytes promised beyond the ones sent, to cut an answer short
    delay = 0

    def do_GET(self):
        cls = type(self)
        time.sleep(cls.delay)
        data = cls.body.encode()
        self.send_response(cls.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data) + cls.promised))
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    def log_message(self, *args):
        pass


class FailuresTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeCrossRef)
        cls.http.daemon_threads = True
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def setUp(self):
        self.answer(200, "{}")
        self.use(CROSSREF_BASE=f"http://127.0.0.1:{self.http.server_port}", MAILTO=MAILTO)

    def use(self, **settings):
        patch = mock.patch.multiple(server, **settings)
        patch.start()
        self.addCleanup(patch.stop)

    def answer(self, status, body, promised=0, delay=0):
        FakeCrossRef.status, FakeCrossRef.body = status, body
        FakeCrossRef.promised, FakeCrossRef.delay = promised, delay

    def every_tool_says(self, expected):
        for name, arguments in CALLS.items():
            with self.subTest(tool=name):
                text = getattr(server, name)(**arguments)
                self.assertEqual(text, expected)
                self.assertNotIn(MAILTO, text)

    def test_the_calls_cover_every_tool_that_asks_crossref(self):
        tools = {n for n in dir(server) if n.startswith("crossref_") and "export" not in n}
        self.assertEqual(tools, set(CALLS))

    def test_an_unknown_doi_is_not_found(self):
        self.answer(404, "Resource not found.")
        for name in ("crossref_doi_lookup", "crossref_references"):
            with self.subTest(tool=name):
                text = getattr(server, name)("https://doi.org/10.5555/nothing")
                self.assertTrue(text.startswith("DOI not found in CrossRef: 10.5555/nothing."), text)
                self.assertIn("DataCite", text)

    def test_an_unknown_journal_is_not_found(self):
        self.answer(404, "Resource not found.")
        self.assertEqual(server.crossref_journal_works("0000-0000"), "CrossRef has no journal with ISSN 0000-0000.")

    def test_a_server_error(self):
        self.answer(503, "<html>Down</html>")
        self.every_tool_says("CrossRef had a problem of its own (HTTP 503). Try again shortly.")

    def test_rate_limiting(self):
        self.answer(429, "Too many requests")
        self.every_tool_says("CrossRef is limiting how fast requests can be made. Try again in a minute.")

    def test_a_refusal_gives_crossrefs_reason_without_the_address(self):
        self.answer(400, json.dumps({
            "status": "failed",
            "message-type": "validation-failure",
            "message": [{"type": "parameter-not-allowed", "value": "x", "message": f"Bad value near {MAILTO}"}],
        }))
        self.every_tool_says("CrossRef refused the request (HTTP 400): Bad value near (CROSSREF_MAILTO).")

    def test_a_refusal_without_a_reason(self):
        self.answer(403, "<html>Blocked</html>")
        self.every_tool_says("CrossRef refused the request (HTTP 403).")

    def test_an_unreadable_answer_is_not_no_results(self):
        for body in ("<html>Down for maintenance</html>", "[]", "{}", '{"message": null}'):
            with self.subTest(body=body):
                self.answer(200, body)
                self.every_tool_says("CrossRef sent an answer that could not be read. Try again shortly.")

    def test_no_answer_in_time(self):
        self.use(TIMEOUT=0.2)
        self.answer(200, "{}", delay=0.6)
        self.every_tool_says("CrossRef did not answer within 0.2 seconds. Try again shortly.")

    def test_no_connection(self):
        lost = "Could not reach CrossRef, or the connection was lost. Check the network connection."
        self.answer(200, '{"message": {', promised=500)
        self.every_tool_says(lost)
        with socket.socket() as unused:  # a port that nothing listens on once this closes
            unused.bind(("127.0.0.1", 0))
            port = unused.getsockname()[1]
        self.use(CROSSREF_BASE=f"http://127.0.0.1:{port}")
        self.every_tool_says(lost)

    def test_an_empty_result_is_still_no_results(self):
        self.answer(200, json.dumps({"message": {"total-results": 0, "items": []}}))
        self.assertEqual(server.crossref_search("zzzz"), "No results found for 'zzzz'.")
        self.assertEqual(server.crossref_funder_search("zzzz"), "No funders found for 'zzzz'.")

    def test_the_two_copies_of_the_server_match(self):
        self.assertEqual((ROOT / "server.py").read_bytes(), pathlib.Path(server.__file__).read_bytes())


if __name__ == "__main__":
    unittest.main()
