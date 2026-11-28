"""Recovered offline and dual-mode contract-guarded adapters package."""
from .compat_bridge import (C_TICKET_001_FIELD_PAIRS, NonSyntheticSourceError,
                            build_report_from_adapter, build_report_from_crm,
                            bridge_mapping, crm_page_to_compat_payload,
                            otobo_tickets_to_compat_payload)
from .crm_adapter import (SOURCE_READONLY_TRANSPORT, ContractDriftError, CordysCRMAdapter,
                          CustomerDetail, CustomerPage, CustomerSummary,
                          IncompleteCustomerListError)
from .mapping import (CROSS_SYSTEM_MAPPING_STATUS, CRM_FIELD_STATUS, OTOBO_FIELD_STATUS,
                      REQUIRED_CRM_FIELDS, REQUIRED_OTOBO_FIELDS, UnverifiedFieldError,
                      require_verified, require_verified_for_readonly)
from .transport import (READONLY_POST_PATHS, TRANSIENT_HTTP_STATUSES, MockTransport,
                        OfflineNetworkDisabled, OfflineTransport, ReadonlyTransport,
                        ReadonlyViolationError, Response, TransientUpstreamError,
                        Transport, TransportError, is_offline_transport,
                        is_readonly_transport)

__all__ = [
    "C_TICKET_001_FIELD_PAIRS", "NonSyntheticSourceError", "build_report_from_adapter",
    "build_report_from_crm", "bridge_mapping", "crm_page_to_compat_payload",
    "otobo_tickets_to_compat_payload", "IncompleteCustomerListError",
    "SOURCE_READONLY_TRANSPORT", "ContractDriftError", "CordysCRMAdapter",
    "CustomerDetail", "CustomerPage", "CustomerSummary", "CROSS_SYSTEM_MAPPING_STATUS",
    "CRM_FIELD_STATUS", "OTOBO_FIELD_STATUS", "REQUIRED_CRM_FIELDS",
    "REQUIRED_OTOBO_FIELDS", "UnverifiedFieldError", "require_verified",
    "require_verified_for_readonly", "READONLY_POST_PATHS", "TRANSIENT_HTTP_STATUSES",
    "MockTransport", "OfflineNetworkDisabled", "OfflineTransport", "ReadonlyTransport",
    "ReadonlyViolationError", "Response", "TransientUpstreamError", "Transport",
    "TransportError", "is_offline_transport", "is_readonly_transport",
]
