"""Synthetic regression checks for the archived FNOS Hermes plugin."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gateway.session_context import clear_session_vars, set_session_vars

from plugin.companyos import api
from plugin.companyos.adapters.base import ParamError
from plugin.companyos.adapters.cordys import CordysAdapter
from plugin.companyos.audit import AuditLog
from plugin.companyos.http_client import Response


def response(payload):
    return Response(200, json.dumps({"code": 100200, "data": payload}).encode(), "application/json")


class CordysBaselineTests(unittest.TestCase):
    def setUp(self):
        self.adapter = CordysAdapter({
            "base_url": "https://cordys.example.invalid",
            "access_key_env": "BASELINE_TEST_ACCESS",
            "secret_key_env": "BASELINE_TEST_SECRET",
            "paths": {"customer.get": {"method": "GET", "path": "/account/get/{id}"}},
        })
        self.enterContext(patch.dict(os.environ, {
            "BASELINE_TEST_ACCESS": "synthetic-access",
            "BASELINE_TEST_SECRET": "synthetic-secret",
        }, clear=True))
        self.transport = self.enterContext(patch("plugin.companyos.adapters.cordys.request"))

    def test_customer_route_uses_configured_path_parameter(self):
        self.transport.return_value = response({"id": "SYN #1"})
        self.assertEqual(self.adapter.read("customer.get", {"id": "SYN #1"}), {"customer": {"id": "SYN #1"}})
        self.transport.assert_called_once_with(
            "GET",
            "https://cordys.example.invalid/account/get/SYN%20%231",
            headers={"X-Access-Key": "synthetic-access", "X-Secret-Key": "synthetic-secret",
                     "Content-Type": "application/json", "Accept": "application/json"},
            body=None,
            timeout=10.0,
        )
        self.transport.reset_mock()
        with self.assertRaises(ParamError):
            self.adapter.read("customer.get", {"id": "SYN/01"})
        self.transport.assert_not_called()

    def test_contact_update_preserves_fields_read_from_cordys(self):
        self.transport.side_effect = [
            response({"id": "SYN-C1", "customerId": "SYN-A1", "name": "Synthetic",
                      "owner": "SYN-OWNER", "moduleFields": [{"fieldId": "KEEP", "fieldValue": "a"}]}),
            response({"id": "SYN-C1"}),
        ]
        result = self.adapter.write("contact.update", {
            "id": "SYN-C1",
            "contact": {"phone": "synthetic-phone", "moduleFields": [{"fieldId": "ADD", "fieldValue": "b"}]},
        })
        self.assertEqual(result, {"updated": True, "id": "SYN-C1"})
        read, write = self.transport.call_args_list
        self.assertEqual(read.args, ("GET", "https://cordys.example.invalid/account/contact/get/SYN-C1"))
        self.assertEqual(write.args, ("POST", "https://cordys.example.invalid/account/contact/update"))
        self.assertEqual(json.loads(write.kwargs["body"]), {
            "id": "SYN-C1", "customerId": "SYN-A1", "name": "Synthetic", "owner": "SYN-OWNER",
            "phone": "synthetic-phone",
            "moduleFields": [{"fieldId": "KEEP", "fieldValue": "a"}, {"fieldId": "ADD", "fieldValue": "b"}],
        })


class AuditBaselineTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.audit = self.root / "audit.jsonl"
        policy = self.root / "policy.json"
        policy.write_text(json.dumps({
            "users": {"synthetic-auditor": "auditor"},
            "roles": {"auditor": ["status", "audit"]},
            "tools": {
                "companyos_status": {"operations": {"read": "status"}},
                "companyos_audit_verify": {"operations": {"audit": "audit"}},
            },
        }), encoding="utf-8")
        self.enterContext(patch.dict(os.environ, {
            "COMPANYOS_POLICY": str(policy), "COMPANYOS_SYSTEMS": str(self.root / "no-systems.json"),
            "COMPANYOS_STATE_DIR": str(self.root), "COMPANYOS_AUDIT": str(self.audit),
            "COMPANYOS_WRITE_ENABLED": "0",
        }, clear=True))

    def test_status_and_verify_append_correlated_audit_events(self):
        tokens = set_session_vars(platform="weixin", source="weixin", chat_id="synthetic-chat",
                                  chat_type="dm", user_id="synthetic-auditor",
                                  session_key="synthetic-key", session_id="synthetic-session",
                                  chat_name="Synthetic", user_name="Synthetic")
        self.addCleanup(clear_session_vars, tokens)
        status = json.loads(api.companyos_status())
        verification = json.loads(api.companyos_audit_verify())
        records = [json.loads(line) for line in self.audit.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(status["ok"] and verification["ok"])
        self.assertEqual(status["write_switch"], "closed")
        self.assertEqual(verification["records"], 2)
        self.assertEqual([r["tool"] for r in records], ["companyos_status", "companyos_audit_verify"])
        self.assertEqual([r["request_id"] for r in records], [status["request_id"], verification["request_id"]])
        self.assertNotEqual(status["request_id"], verification["request_id"])
        self.assertTrue(all(r["backend_called"] is False for r in records))
        self.assertEqual(records[1]["prev_hash"], records[0]["hash"])

    def test_audit_chain_identifies_record_change_and_tail_truncation(self):
        log = AuditLog(self.audit)
        log.append("synthetic", decision="allow")
        log.append("synthetic", decision="deny")
        original = self.audit.read_text(encoding="utf-8").splitlines()
        self.assertTrue(log.verify()["ok"])
        self.audit.write_text(original[0] + "\n", encoding="utf-8")
        self.assertEqual(log.verify()["reason"], "head_mismatch")
        changed = json.loads(original[0])
        changed["decision"] = "modified"
        self.audit.write_text(json.dumps(changed) + "\n" + original[1] + "\n", encoding="utf-8")
        self.assertEqual(log.verify()["reason"], "hash_mismatch")


if __name__ == "__main__":
    unittest.main()
