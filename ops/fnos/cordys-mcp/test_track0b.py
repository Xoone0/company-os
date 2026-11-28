import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import server_cordys as mcp


class Backend(BaseHTTPRequestHandler):
    routes = {
        "/account/get/A%2FB%20C": (200, "application/json; charset=utf-8", {"code": 100200, "data": {"id": "A/B C"}}),
        "/account/get/PLAIN": (200, "text/plain", {"code": 100200, "data": {"id": "PLAIN"}}),
        "/account/get/MALFORMED": (200, "application/json", b"{"),
        "/account/get/MISSING": (200, "application/json", {"code": 100400}),
        "/account/get/NULL": (200, "application/json", {"code": 100200, "data": None}),
        "/account/get/WRONG": (200, "application/json", {"code": 100200, "data": {"id": "OTHER"}}),
        "/account/get/HTTP404": (404, "text/plain", b"missing"),
        "/lead/get?id=L1": (200, "application/json", {"code": 100200, "data": {"id": "L1"}}),
    }

    def do_GET(self):
        self.server.paths.append(self.path)
        status, media_type, body = self.routes.get(self.path, (200, "text/plain", b"unexpected query"))
        self.respond(status, media_type, body)

    def do_POST(self):
        self.server.paths.append(self.path)
        self.rfile.read(int(self.headers["Content-Length"]))
        self.respond(200, "application/json", {"code": 100200, "data": {"list": [{"id": "A/B C"}], "total": 1}})

    def respond(self, status, media_type, body):
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

    def log_message(self, *args):
        pass


class CustomerDetailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = ThreadingHTTPServer(("127.0.0.1", 0), Backend)
        cls.backend.paths = []
        cls.addClassCleanup(cls.backend.server_close)
        worker = threading.Thread(target=cls.backend.serve_forever, daemon=True)
        worker.start()
        cls.addClassCleanup(worker.join, 2)
        cls.addClassCleanup(cls.backend.shutdown)
        previous = mcp.CORDYS
        cls.addClassCleanup(setattr, mcp, "CORDYS", previous)
        client = mcp.Cordys()
        client.base = f"http://127.0.0.1:{cls.backend.server_port}"
        client.access = client.secret = "synthetic"
        mcp.CORDYS = client

    def call(self, kind, customer_id):
        response = mcp.call_tool("cordys_get", {"kind": kind, "id": customer_id})
        return response["isError"], json.loads(response["content"][0]["text"])

    def test_customer_id_is_encoded_in_the_path(self):
        self.assertEqual(self.call("customer", " A/B C "), (False, {"id": "A/B C"}))
        self.assertEqual(self.backend.paths[-1], "/account/get/A%2FB%20C")

    def test_invalid_ids_never_reach_backend(self):
        for customer_id in ("", "  ", ".", " .. ", 42):
            with self.subTest(customer_id=customer_id):
                previous = len(self.backend.paths)
                self.assertEqual(self.call("customer", customer_id), (True, {"error": "invalid_customer_id"}))
                self.assertEqual(len(self.backend.paths), previous)

    def test_structured_customer_backend_errors(self):
        cases = {
            "PLAIN": "unexpected_content_type",
            "MALFORMED": "invalid_json",
            "MISSING": "backend_error_code",
            "NULL": "customer_not_found",
            "WRONG": "customer_id_mismatch",
            "HTTP404": "http_404",
        }
        for customer_id, expected in cases.items():
            with self.subTest(customer_id=customer_id):
                is_error, body = self.call("customer", customer_id)
                self.assertTrue(is_error)
                self.assertEqual(body.get("error"), expected)

    def test_existing_lead_detail_and_customer_list(self):
        self.assertEqual(self.call("lead", "L1"), (False, {"id": "L1"}))
        self.assertEqual(self.backend.paths[-1], "/lead/get?id=L1")
        result = mcp.call_tool("cordys_customers", {"current": 1, "page_size": 1})
        data = json.loads(result["content"][0]["text"])
        self.assertFalse(result["isError"])
        self.assertEqual((data["count"], data["list"][0]["id"]), (1, "A/B C"))
        self.assertEqual(self.backend.paths[-1], "/account/page")
