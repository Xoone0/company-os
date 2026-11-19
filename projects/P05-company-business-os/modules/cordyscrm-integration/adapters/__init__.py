"""Recovered offline adapters package."""
from .compat_bridge import (C_TICKET_001_FIELD_PAIRS, NonSyntheticSourceError,
                            build_report_from_adapter, build_report_from_crm,
                            bridge_mapping, crm_page_to_compat_payload,
                            otobo_tickets_to_compat_payload)
from .crm_adapter import (ContractDriftError, CordysCRMAdapter, CustomerDetail,
                          CustomerPage, CustomerSummary, IncompleteCustomerListError)
from .mapping import (CRM_FIELD_STATUS, OTOBO_FIELD_STATUS,
                      UnverifiedFieldError, require_verified)
from .transport import (MockTransport, OfflineNetworkDisabled, OfflineTransport,
                        Response, Transport, TransportError)

__all__ = [
    "C_TICKET_001_FIELD_PAIRS", "NonSyntheticSourceError", "build_report_from_adapter",
    "build_report_from_crm", "bridge_mapping", "crm_page_to_compat_payload",
    "otobo_tickets_to_compat_payload", "IncompleteCustomerListError",
    "ContractDriftError", "CordysCRMAdapter", "CustomerDetail", "CustomerPage",
    "CustomerSummary", "CRM_FIELD_STATUS", "OTOBO_FIELD_STATUS",
    "UnverifiedFieldError", "require_verified", "MockTransport",
    "OfflineNetworkDisabled", "OfflineTransport", "Response", "Transport",
    "TransportError",
]
