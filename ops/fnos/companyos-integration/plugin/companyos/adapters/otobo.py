"""OTOOBO adapter (GenericInterface HTTP::REST).

Two auth modes:
  session — POST /Session with UserLogin/Password, then SessionID per call
            (this is what the deployed `Hermes-Ticket` webservice uses);
  body    — UserLogin/Password in each request body (OTOBO default docs).

Routes are per-operation and configurable; the deployed webservice exposes
`/Session`, `GET /Ticket/{TicketID}` and `POST /Ticket`.
"""
from __future__ import annotations

import base64
import json
import re
import urllib.parse
from typing import Optional

from ..http_client import BackendError, request
from .. import systems
from .base import Adapter, ParamError, require_dict, require_str

_TICKET_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

DEFAULT_ROUTES = {
    "ticket.get": {"method": "POST", "path": "/TicketGet"},
    "ticket.search": {"method": "POST", "path": "/TicketSearch"},
    "ticket.create": {"method": "POST", "path": "/TicketCreate"},
    "ticket.update": {"method": "POST", "path": "/TicketUpdate"},
}


class OtoboAdapter(Adapter):
    name = "otobo"

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self._sid: Optional[str] = None

    def _base(self) -> str:
        return str(self.cfg.get("base_url") or "").rstrip("/")

    def _route(self, operation: str) -> dict:
        route = (self.cfg.get("routes") or {}).get(operation) or DEFAULT_ROUTES[operation]
        return {"method": str(route.get("method") or "POST").upper(),
                "path": str(route.get("path") or DEFAULT_ROUTES[operation]["path"])}

    def _credential(self) -> tuple[str, str]:
        user = systems.username(self.cfg)
        password = systems.secret(self.cfg, "password_env")
        if not user or not password:
            raise BackendError("missing_credentials")
        return user, password

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if str(self.cfg.get("auth", "body")) == "basic":
            user, password = self._credential()
            raw = base64.b64encode((user + ":" + password).encode("utf-8")).decode("ascii")
            headers["Authorization"] = "Basic " + raw
        return headers

    def _session_id(self) -> str:
        if self._sid:
            return self._sid
        user, password = self._credential()
        body = json.dumps({"UserLogin": user, "Password": password}).encode("utf-8")
        self._log("session", "POST /Session")
        resp = request("POST", self._base() + "/Session", headers=self._headers(), body=body,
                       timeout=float(self.cfg.get("timeout_seconds", 10)))
        data = resp.json()
        sid = str(data.get("SessionID") or "")
        if not sid:
            raise BackendError("otobo_session_failed")
        self._sid = sid
        return sid

    def _login(self) -> dict:
        if str(self.cfg.get("auth", "body")) != "body":
            return {}
        user, password = self._credential()
        return {"UserLogin": user, "Password": password}

    def _call(self, operation: str, payload: dict, *, ticket_id: str = "") -> dict:
        route = self._route(operation)
        path = route["path"]
        if "{ticket_id}" in path:
            if not ticket_id:
                raise ParamError("missing_ticket_id")
            path = path.replace("{ticket_id}", urllib.parse.quote(ticket_id))
        url = self._base() + path
        body_payload = dict(payload)
        if str(self.cfg.get("auth", "body")) == "session":
            body_payload["SessionID"] = self._session_id()
        self._log(operation, route["method"] + " " + route["path"])
        if route["method"] == "GET":
            query = {k: v for k, v in body_payload.items() if isinstance(v, (str, int))}
            url = url + ("?" + urllib.parse.urlencode(query) if query else "")
            body = None
        else:
            body = json.dumps(body_payload, ensure_ascii=False).encode("utf-8")
        resp = request(route["method"], url, headers=self._headers(), body=body,
                       timeout=float(self.cfg.get("timeout_seconds", 10)))
        return resp.json()

    def read(self, operation: str, params: dict) -> dict:
        if operation == "ticket.get":
            ticket_id = require_str(params, "ticket_id", max_len=32)
            if not _TICKET_ID.match(ticket_id):
                raise ParamError("invalid_ticket_id")
            data = self._call(operation, {**self._login(), "TicketID": ticket_id,
                                          "AllArticles": int(params.get("all_articles", 0))},
                              ticket_id=ticket_id)
            tickets = data.get("Ticket")
            if isinstance(tickets, list):
                if not tickets:
                    raise BackendError("ticket_not_found")
                ticket = tickets[0]
            elif isinstance(tickets, dict):
                ticket = tickets
            else:
                raise BackendError("backend_invalid_payload")
            return {"ticket": ticket}
        if operation == "ticket.search":
            query = require_dict(params, "query")
            if not query:
                raise ParamError("empty_query")
            limit = max(1, min(int(params.get("limit", 10)), 100))
            data = self._call(operation, {**self._login(), "Ticket": query, "Limit": limit,
                                          "Offset": int(params.get("offset", 0))})
            return {"ticket_ids": data.get("TicketID") or [], "total": data.get("TotalCount")}
        raise BackendError("unsupported_operation")

    def write(self, operation: str, params: dict) -> dict:
        if operation == "ticket.create":
            ticket = require_dict(params, "ticket")
            article = require_dict(params, "article")
            if not ticket.get("Title") or not (ticket.get("Queue") or ticket.get("QueueID")):
                raise ParamError("ticket_title_and_queue_required")
            data = self._call(operation, {**self._login(), "Ticket": ticket, "Article": article})
            if not data.get("TicketID"):
                raise BackendError("otobo_rejected:" + str(data.get("Error") or "unknown")[:80])
            return {"ticket_id": str(data["TicketID"]), "ticket_number": data.get("TicketNumber")}
        if operation == "ticket.update":
            ticket_id = require_str(params, "ticket_id", max_len=32)
            if not _TICKET_ID.match(ticket_id):
                raise ParamError("invalid_ticket_id")
            body = {**self._login()}
            if params.get("ticket"):
                body["Ticket"] = require_dict(params, "ticket")
            if params.get("article"):
                body["Article"] = require_dict(params, "article")
            if set(body) <= set(self._login()):
                raise ParamError("empty_update")
            data = self._call(operation, body, ticket_id=ticket_id)
            return {"ticket_id": str(data.get("TicketID") or ticket_id)}
        raise BackendError("unsupported_operation")
