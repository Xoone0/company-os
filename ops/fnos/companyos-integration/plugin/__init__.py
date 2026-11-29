"""Register Company OS tools (candidate plugin; writes stay closed by default)."""
from __future__ import annotations

from .companyos import api

_SYSTEMS = ["otobo", "cordys", "wikijs", "fnos"]

_READ = {
    "name": "companyos_read",
    "description": "Read from an integrated system (OTOOBO, CordysCRM, Wiki.js, fnOS) through the unified governance layer.",
    "parameters": {
        "type": "object",
        "properties": {
            "system": {"type": "string", "enum": _SYSTEMS},
            "operation": {"type": "string", "description": "e.g. ticket.get, customer.list, page.get, file.list. Cordys: customer.list, customer.get, contact.list, contact.get, lead.list, lead.get, opportunity.list, opportunity.get, follow.list, product.list, form.get (params.module: lead, opportunity, customer, contact or follow)"},
            "params": {"type": "object", "description": "Operation parameters (ticket_id, id, path, query...)"},
        },
        "required": ["system", "operation"],
    },
}

_WRITE_REQUEST = {
    "name": "companyos_write_request",
    "description": "Stage a write. Returns an approval_id; does NOT call any backend. Cordys operations: customer.create and customer.update (params.customer), lead.create (params.lead), opportunity.create (params.opportunity), contact.create (params.contact), follow.create (params.follow); lead.update, opportunity.update and contact.update (params.id plus only the changed fields in params.lead, params.opportunity or params.contact; other fields are kept); lead.transform (params.id, create_opportunity, opportunity_name). Read form.get first for field ids and options. Users speak naturally: record what is known first, then ask for the rest over time, following the company-crm-capture skill. Never invent a value.",
    "parameters": {
        "type": "object",
        "properties": {
            "system": {"type": "string", "enum": _SYSTEMS},
            "operation": {"type": "string"},
            "params": {"type": "object"},
        },
        "required": ["system", "operation", "params"],
    },
}

_APPROVE = {
    "name": "companyos_write_approve",
    "description": "Approve a staged write (admin only, same session as requester).",
    "parameters": {
        "type": "object",
        "properties": {"approval_id": {"type": "string"}},
        "required": ["approval_id"],
    },
}

_EXECUTE = {
    "name": "companyos_write_execute",
    "description": "Execute an approved write exactly once. Requires the global write switch to be open.",
    "parameters": {
        "type": "object",
        "properties": {
            "approval_id": {"type": "string"},
            "system": {"type": "string", "enum": _SYSTEMS},
            "operation": {"type": "string"},
            "params": {"type": "object"},
        },
        "required": ["approval_id", "system", "operation", "params"],
    },
}

_STATUS = {
    "name": "companyos_status",
    "description": "Show integration status: configured systems, write switch, pending approvals, audit chain.",
    "parameters": {"type": "object", "properties": {}},
}

_AUDIT = {
    "name": "companyos_audit_verify",
    "description": "Verify the audit log hash chain and optionally show recent decision records.",
    "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}},
}


def register(ctx) -> None:
    for schema, handler, emoji in (
        (_READ, api.companyos_read, "📥"),
        (_WRITE_REQUEST, api.companyos_write_request, "📝"),
        (_APPROVE, api.companyos_write_approve, "✅"),
        (_EXECUTE, api.companyos_write_execute, "⚙️"),
        (_STATUS, api.companyos_status, "📊"),
        (_AUDIT, api.companyos_audit_verify, "🔐"),
    ):
        ctx.register_tool(
            schema["name"],
            "companyos",
            schema,
            handler,
            description=schema["description"],
            emoji=emoji,
        )
