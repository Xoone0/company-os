#!/usr/bin/env python3
"""cordys-mcp — CordysCRM 只读 MCP（客户/线索/商机/联系人）。

认证：X-Access-Key / X-Secret-Key（公司已有 API Key，存在公司容器 secret 文件里）。
只读：只调用 /page、/get 类查询接口，不提供任何写操作。
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

SERVER_NAME = "cordys-mcp"
SERVER_VERSION = "1.0.0"
DEFAULT_PROTOCOL = "2024-11-05"
SUPPORTED_PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18")
LOG_LOCK = threading.Lock()


def log(event: str, **fields: Any) -> None:
    payload = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": event}
    payload.update(fields)
    with LOG_LOCK:
        print(json.dumps(payload, ensure_ascii=False), flush=True)


def ts(value: Any) -> str | None:
    """Cordys 返回毫秒时间戳，转成可读时间。"""
    if value in (None, "", 0):
        return None
    try:
        millis = int(value)
        return datetime.fromtimestamp(millis / 1000, tz=timezone.utc).astimezone(
            timezone.utc).strftime("%Y-%m-%d %H:%M")
    except Exception:  # noqa: BLE001
        return str(value)


class Cordys:
    def __init__(self) -> None:
        self.base = os.environ.get("CORDYS_BASE_URL", "").rstrip("/")
        self.access = os.environ.get("CORDYS_ACCESS_KEY", "").strip()
        self.secret = os.environ.get("CORDYS_SECRET_KEY", "").strip()
        self.timeout = float(os.environ.get("CORDYS_TIMEOUT", "15"))

    def _headers(self) -> dict:
        return {"X-Access-Key": self.access, "X-Secret-Key": self.secret,
                "Content-Type": "application/json", "Accept": "application/json"}

    def _call(self, method: str, path: str, payload: dict | None = None,
              query: dict | None = None, *, customer_detail: bool = False) -> dict:
        url = self.base + path
        if query:
            url += "?" + urllib.parse.urlencode({k: str(v) for k, v in query.items() if v not in (None, "")})
        body = json.dumps(payload or {}, ensure_ascii=False).encode() if method != "GET" else None
        request = urllib.request.Request(url, data=body, headers=self._headers(), method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                if customer_detail:
                    media_type = response.headers.get_content_type()
                    if media_type != "application/json" and not (
                        media_type.startswith("application/") and media_type.endswith("+json")
                    ):
                        return {"error": "unexpected_content_type"}
                data = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            if customer_detail:
                return {"error": f"http_{exc.code}"}
            return {"error": f"http_{exc.code}", "detail": exc.read()[:300].decode("utf-8", "replace")}
        except (json.JSONDecodeError, UnicodeDecodeError):
            if customer_detail:
                return {"error": "invalid_json"}
            raise
        except (urllib.error.URLError, TimeoutError):
            if customer_detail:
                return {"error": "upstream_unavailable"}
            raise
        if customer_detail:
            if not isinstance(data, dict):
                return {"error": "invalid_customer_response"}
            code = data.get("code")
            if type(code) is not int or code != 100200:
                return {"error": "backend_error_code", "code": code if type(code) is int else None}
            if data.get("success") is False:
                return {"error": "backend_rejected"}
            detail = data.get("data")
            if detail is None or detail == {}:
                return {"error": "customer_not_found"}
            if not isinstance(detail, dict):
                return {"error": "invalid_customer_response"}
            return detail
        if data.get("success") is False:
            return {"error": "backend_rejected", "detail": str(data)[:300]}
        code = data.get("code")
        if isinstance(code, int) and code not in (0, 200, 1000, 100200):
            return {"error": "backend_error_code", "code": code,
                    "detail": data.get("message") or data.get("messageDetail")}
        return data.get("data") or {}

    # ---------- list ----------
    def page(self, path: str, current: int = 1, page_size: int = 20, extra: dict | None = None) -> dict:
        payload = {"current": max(1, int(current or 1)), "pageSize": max(1, min(int(page_size or 20), 100))}
        payload.update(extra or {})
        data = self._call("POST", path, payload)
        if isinstance(data, dict) and data.get("error"):
            return data
        items = (data.get("list") or []) if isinstance(data, dict) else []
        return {"total": data.get("total") if isinstance(data, dict) else None, "count": len(items), "list": items}

    def customers(self, current: int = 1, page_size: int = 20) -> dict:
        data = self.page("/account/page", current, page_size)
        if data.get("error"):
            return data
        data["list"] = [{"id": c.get("id"), "name": c.get("name"), "owner": c.get("ownerName"),
                         "department": c.get("departmentName"), "approval": c.get("approvalStatus"),
                         "created": ts(c.get("createTime")), "last_follow": ts(c.get("latestFollowUpTime"))}
                        for c in data["list"]]
        return data

    def leads(self, current: int = 1, page_size: int = 20) -> dict:
        data = self.page("/lead/page", current, page_size)
        if data.get("error"):
            return data
        data["list"] = [{"id": c.get("id"), "name": c.get("name"), "stage": c.get("stage"),
                         "owner": c.get("ownerName"), "contact": c.get("contact"), "phone": c.get("phone"),
                         "created": ts(c.get("createTime"))} for c in data["list"]]
        return data

    def opportunities(self, current: int = 1, page_size: int = 20) -> dict:
        data = self.page("/opportunity/page", current, page_size)
        if data.get("error"):
            return data
        data["list"] = [{"id": c.get("id"), "name": c.get("name"), "customer": c.get("customerName"),
                         "amount": c.get("amount"), "stage": c.get("stageName") or c.get("stage"),
                         "contact": c.get("contactName"), "owner": c.get("ownerName"),
                         "created": ts(c.get("createTime"))} for c in data["list"]]
        return data

    def contacts(self, current: int = 1, page_size: int = 20, customer_id: str | None = None) -> dict:
        extra = {"customerId": customer_id} if customer_id else None
        data = self.page("/account/contact/page", current, page_size, extra)
        if data.get("error"):
            return data
        data["list"] = [{"id": c.get("id"), "customer_id": c.get("customerId"), "name": c.get("name"),
                         "phone": c.get("phone"), "owner": c.get("ownerName"), "enabled": c.get("enable")}
                        for c in data["list"]]
        return data

    def generic_page(self, path: str, current: int = 1, page_size: int = 20,
                     keep: tuple[str, ...] = ()) -> dict:
        data = self.page(path, current, page_size)
        if data.get("error"):
            return data
        trimmed = []
        for item in data.get("list") or []:
            if not isinstance(item, dict):
                continue
            picked = {}
            for key, value in item.items():
                low = key.lower()
                if any(k in low for k in keep):
                    picked[key] = value
            trimmed.append(picked or item)
        return {"total": data.get("total"), "count": len(trimmed), "list": trimmed}

    def contracts(self, current: int = 1, page_size: int = 20) -> dict:
        return self.generic_page("/contract/page", current, page_size,
                                 ("id", "name", "no", "amount", "status", "stage", "customer",
                                  "createtime", "updatetime", "approval", "sign"))

    def orders(self, current: int = 1, page_size: int = 20) -> dict:
        return self.generic_page("/order/page", current, page_size,
                                 ("id", "name", "no", "amount", "status", "stage", "customer",
                                  "createtime", "updatetime", "approval"))

    def invoices(self, current: int = 1, page_size: int = 20) -> dict:
        return self.generic_page("/invoice/page", current, page_size,
                                 ("id", "no", "amount", "status", "customer", "createtime", "type"))

    # ---------- get ----------
    def get(self, kind: str, item_id: str) -> dict:
        if kind == "customer":
            customer_id = item_id.strip() if isinstance(item_id, str) else ""
            if customer_id in {"", ".", ".."}:
                return {"error": "invalid_customer_id"}
            encoded_id = urllib.parse.quote(customer_id, safe="")
            detail = self._call("GET", f"/account/get/{encoded_id}", customer_detail=True)
            if "error" in detail:
                return detail
            if detail.get("id") != customer_id:
                return {"error": "customer_id_mismatch"}
            return detail

        paths = {"lead": "/lead/get", "opportunity": "/opportunity/get", "contact": "/account/contact/get"}
        if kind not in paths:
            raise ValueError(f"未知类型 {kind!r}，可用：{['customer', *paths]}")
        data = self._call("GET", paths[kind], query={"id": item_id})
        if isinstance(data, dict) and data.get("error"):
            return data
        return data if isinstance(data, dict) else {"data": data}

    def stats(self) -> dict:
        customers = self.customers(1, 1)
        leads = self.leads(1, 1)
        opportunities = self.opportunities(1, 1)
        contracts = self.contracts(1, 1)
        orders = self.orders(1, 1)
        return {"customers_total": customers.get("total"), "leads_total": leads.get("total"),
                "opportunities_total": opportunities.get("total"),
                "contracts_total": contracts.get("total"), "orders_total": orders.get("total")}


CORDYS = Cordys()

TOOLS = [
    {"name": "cordys_customers", "description": "CordysCRM 客户列表（分页）。",
     "inputSchema": {"type": "object", "properties": {
         "current": {"type": "integer"}, "page_size": {"type": "integer"}},
         "required": []}, "annotations": {"readOnlyHint": True}},
    {"name": "cordys_leads", "description": "CordysCRM 线索列表（分页）。",
     "inputSchema": {"type": "object", "properties": {
         "current": {"type": "integer"}, "page_size": {"type": "integer"}},
         "required": []}, "annotations": {"readOnlyHint": True}},
    {"name": "cordys_opportunities", "description": "CordysCRM 商机列表（分页，含金额/阶段）。",
     "inputSchema": {"type": "object", "properties": {
         "current": {"type": "integer"}, "page_size": {"type": "integer"}},
         "required": []}, "annotations": {"readOnlyHint": True}},
    {"name": "cordys_contacts", "description": "CordysCRM 联系人列表（可按客户过滤，含电话）。",
     "inputSchema": {"type": "object", "properties": {
         "current": {"type": "integer"}, "page_size": {"type": "integer"},
         "customer_id": {"type": "string"}},
         "required": []}, "annotations": {"readOnlyHint": True}},
    {"name": "cordys_get", "description": "按 id 读取单条记录：kind=customer/lead/opportunity/contact。",
     "inputSchema": {"type": "object", "properties": {
         "kind": {"type": "string", "enum": ["customer", "lead", "opportunity", "contact"]},
         "id": {"type": "string"}}, "required": ["kind", "id"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "cordys_contracts", "description": "CordysCRM 合同列表（分页，只读）。",
     "inputSchema": {"type": "object", "properties": {
         "current": {"type": "integer"}, "page_size": {"type": "integer"}},
         "required": []}, "annotations": {"readOnlyHint": True}},
    {"name": "cordys_orders", "description": "CordysCRM 订单列表（分页，只读）。",
     "inputSchema": {"type": "object", "properties": {
         "current": {"type": "integer"}, "page_size": {"type": "integer"}},
         "required": []}, "annotations": {"readOnlyHint": True}},
    {"name": "cordys_invoices", "description": "CordysCRM 发票列表（分页，只读）。",
     "inputSchema": {"type": "object", "properties": {
         "current": {"type": "integer"}, "page_size": {"type": "integer"}},
         "required": []}, "annotations": {"readOnlyHint": True}},
    {"name": "cordys_stats", "description": "客户/线索/商机总量统计。",
     "inputSchema": {"type": "object", "properties": {}}, "annotations": {"readOnlyHint": True}},
]


def tool_result(payload: Any, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}], "isError": is_error}


def call_tool(name: str, args: dict) -> dict:
    try:
        if name == "cordys_customers":
            return tool_result(CORDYS.customers(int(args.get("current") or 1), int(args.get("page_size") or 20)))
        if name == "cordys_leads":
            return tool_result(CORDYS.leads(int(args.get("current") or 1), int(args.get("page_size") or 20)))
        if name == "cordys_opportunities":
            return tool_result(CORDYS.opportunities(int(args.get("current") or 1), int(args.get("page_size") or 20)))
        if name == "cordys_contacts":
            return tool_result(CORDYS.contacts(int(args.get("current") or 1), int(args.get("page_size") or 20),
                                              args.get("customer_id")))
        if name == "cordys_get":
            kind = str(args.get("kind") or "")
            item_id = args.get("id")
            if kind == "customer":
                result = CORDYS.get(kind, item_id)
                return tool_result(result, is_error="error" in result)
            return tool_result(CORDYS.get(kind, str(item_id or "")))
        if name == "cordys_contracts":
            return tool_result(CORDYS.contracts(int(args.get("current") or 1), int(args.get("page_size") or 20)))
        if name == "cordys_orders":
            return tool_result(CORDYS.orders(int(args.get("current") or 1), int(args.get("page_size") or 20)))
        if name == "cordys_invoices":
            return tool_result(CORDYS.invoices(int(args.get("current") or 1), int(args.get("page_size") or 20)))
        if name == "cordys_stats":
            return tool_result(CORDYS.stats())
        return tool_result({"error": f"unknown tool: {name}"}, is_error=True)
    except Exception as exc:  # noqa: BLE001
        log("tool.error", tool=name, error=f"{type(exc).__name__}: {str(exc)[:200]}")
        return tool_result({"error": f"{type(exc).__name__}: {str(exc)[:200]}"}, is_error=True)


class Runtime:
    def __init__(self) -> None:
        self.mcp_token = os.environ.get("CORDYS_MCP_TOKEN", "").strip()
        self.started = time.time()


class Handler(BaseHTTPRequestHandler):
    server_version = f"{SERVER_NAME}/{SERVER_VERSION}"
    protocol_version = "HTTP/1.1"

    @property
    def rt(self) -> Runtime:
        return self.server.runtime  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: N802
        return

    def _send(self, status: int, payload: dict, extra: dict | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _auth(self) -> bool:
        import hmac
        header = self.headers.get("Authorization") or ""
        if not header.startswith("Bearer "):
            return False
        return bool(self.rt.mcp_token) and hmac.compare_digest(header[len("Bearer "):].strip(), self.rt.mcp_token)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/healthz"):
            self._send(200, {"status": "ok", "server": SERVER_NAME, "version": SERVER_VERSION,
                             "base": CORDYS.base, "tools": [t["name"] for t in TOOLS],
                             "uptime": round(time.time() - self.rt.started, 1)})
            return
        self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self.path.startswith("/mcp"):
            self._send(404, {"error": "not found"})
            return
        if not self._auth():
            self._send(401, {"error": "unauthorized"}, {"WWW-Authenticate": 'Bearer realm="cordys"'})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > 4 * 1024 * 1024:
            self._send(200, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "bad body"}})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:  # noqa: BLE001
            self._send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            return
        method, rid = payload.get("method"), payload.get("id")
        params = payload.get("params") or {}
        if method in {"notifications/initialized", "notifications/cancelled"}:
            self._send(202, {})
            return
        if method == "initialize":
            requested = params.get("protocolVersion") if isinstance(params, dict) else None
            version = requested if requested in SUPPORTED_PROTOCOLS else DEFAULT_PROTOCOL
            self._send(200, {"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}}})
            return
        if method == "ping":
            self._send(200, {"jsonrpc": "2.0", "id": rid, "result": {}})
            return
        if method == "tools/list":
            self._send(200, {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}})
            return
        if method == "tools/call":
            name = str(params.get("name") or "")
            args = params.get("arguments") or {}
            if not isinstance(args, dict):
                self._send(200, {"jsonrpc": "2.0", "id": rid,
                                 "error": {"code": -32602, "message": "arguments must be object"}})
                return
            result = call_tool(name, args)
            log("mcp.tools_call", tool=name, is_error=result.get("isError"))
            self._send(200, {"jsonrpc": "2.0", "id": rid, "result": result})
            return
        self._send(200, {"jsonrpc": "2.0", "id": rid,
                         "error": {"code": -32601, "message": f"method not implemented: {method}"}})


class Server(ThreadingHTTPServer):
    allow_reuse_address = True


def main() -> int:
    host = os.environ.get("CORDYS_MCP_HOST", "0.0.0.0")
    port = int(os.environ.get("CORDYS_MCP_PORT", "8804"))
    if not os.environ.get("CORDYS_MCP_TOKEN") or not CORDYS.base or not CORDYS.access:
        print("[FATAL] CORDYS_MCP_TOKEN / CORDYS_BASE_URL / CORDYS_ACCESS_KEY required", flush=True)
        return 2
    server = Server((host, port), Handler)
    server.runtime = Runtime()
    log("startup.ok", server=SERVER_NAME, host=host, port=port, base=CORDYS.base)
    try:
        server.serve_forever(poll_interval=0.3)
    except Exception:  # noqa: BLE001
        log("server.crashed")
        return 1
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

