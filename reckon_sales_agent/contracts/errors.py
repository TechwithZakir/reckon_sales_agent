"""Typed errors. message_for_user is plain language; detail is for logs and admins and never holds secrets."""


class SalesAgentError(Exception):
    code = "error"

    def __init__(self, message_for_user: str, detail: str = "", code: str | None = None):
        super().__init__(message_for_user)
        self.message_for_user = message_for_user
        self.detail = detail
        if code:
            self.code = code


class PermissionDenied(SalesAgentError):
    code = "permission_denied"


class BudgetExceeded(SalesAgentError):
    code = "budget_exceeded"


class ApprovalRequired(SalesAgentError):
    code = "approval_required"


class ProviderUnavailable(SalesAgentError):  # retryable
    code = "provider_unavailable"


class ProviderRejected(SalesAgentError):
    code = "provider_rejected"


class StorageNotConnected(SalesAgentError):
    code = "storage_not_connected"


class StorageUploadFailed(SalesAgentError):  # retryable (uploads are idempotent)
    code = "storage_upload_failed"


class ValidationFailed(SalesAgentError):
    code = "validation_failed"


class Cancelled(SalesAgentError):
    code = "cancelled"


class Timeout(SalesAgentError):  # retryable
    code = "timeout"


RETRYABLE = (ProviderUnavailable, StorageUploadFailed, Timeout)
