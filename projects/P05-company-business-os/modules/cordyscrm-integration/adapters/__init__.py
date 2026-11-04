"""Recovered offline adapters package."""
from .compat_bridge import build_report_from_adapter, bridge_mapping, crm_page_to_compat_payload
from .crm_adapter import (ContractDriftError, CordysCRMAdapter, CustomerDetail,
                          CustomerPage, CustomerSummary)
from .mapping import (CRM_FIELD_STATUS, OTOBO_FIELD_STATUS,
                      UnverifiedFieldError, require_verified)
from .transport import (MockTransport, OfflineNetworkDisabled, OfflineTransport,
                        Response, Transport, TransportError)

__all__ = [
    "build_report_from_adapter", "bridge_mapping", "crm_page_to_compat_payload",
    "ContractDriftError", "CordysCRMAdapter", "CustomerDetail", "CustomerPage",
    "CustomerSummary", "CRM_FIELD_STATUS", "OTOBO_FIELD_STATUS",
    "UnverifiedFieldError", "require_verified", "MockTransport",
    "OfflineNetworkDisabled", "OfflineTransport", "Response", "Transport",
    "TransportError",
]
