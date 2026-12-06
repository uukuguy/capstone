"""Pluggable identity provider boundary for local accounts and intranet SSO proxies."""

from __future__ import annotations

from dataclasses import dataclass
import hmac
from typing import Any, Protocol

from fastapi import Request

from .user_auth_store import AccountAlreadyExists, AuthStoreError

SESSION_COOKIE_NAME = "capstone_session"


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    user_id: str
    username: str
    display_name: str
    role: str
    auth_provider: str
    personal_workspace: str
    default_workspace: str
    via_cookie: bool = False

    def to_user_document(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "username": self.username,
            "display_name": self.display_name,
            "role": self.role,
            "auth_provider": self.auth_provider,
            "personal_workspace": self.personal_workspace,
            "default_workspace": self.default_workspace,
        }


class IdentityProvider(Protocol):
    provider_id: str

    def authenticate_credentials(self, username: str, password: str) -> dict[str, Any] | None: ...

    def authenticate_request(self, request: Request) -> tuple[dict[str, Any] | None, bool]: ...


class LocalPasswordProvider:
    """Default local username/password + HttpOnly session-cookie provider."""

    provider_id = "local"

    def __init__(self, auth_store: Any, *, cookie_name: str = SESSION_COOKIE_NAME) -> None:
        self._store = auth_store
        self._cookie_name = cookie_name

    def authenticate_credentials(self, username: str, password: str) -> dict[str, Any] | None:
        return self._store.authenticate_local(username, password)

    def authenticate_request(self, request: Request) -> tuple[dict[str, Any] | None, bool]:
        token = request.cookies.get(self._cookie_name, "")
        if not token:
            return None, False
        account = self._store.resolve_session(token)
        return (account, True) if account is not None else (None, False)


class ProxyHeaderIdentityProvider:
    """Trusted reverse-proxy header SSO adapter (disabled unless explicitly configured)."""

    provider_id = "proxy_header"

    def __init__(
        self,
        auth_store: Any,
        *,
        user_header: str = "X-Forwarded-User",
        display_name_header: str = "X-Forwarded-Display-Name",
        proxy_secret: str = "",
        secret_header: str = "X-Capstone-Proxy-Secret",
    ) -> None:
        self._store = auth_store
        self._user_header = user_header
        self._display_name_header = display_name_header
        self._proxy_secret = proxy_secret
        self._secret_header = secret_header

    def authenticate_credentials(self, username: str, password: str) -> dict[str, Any] | None:
        return None

    def authenticate_request(self, request: Request) -> tuple[dict[str, Any] | None, bool]:
        if not self._proxy_secret:
            return None, False
        supplied_secret = request.headers.get(self._secret_header, "")
        if not hmac.compare_digest(supplied_secret, self._proxy_secret):
            return None, False
        subject = (request.headers.get(self._user_header) or "").strip()
        if not subject:
            return None, False
        account = self._store.get_by_external_subject(self.provider_id, subject)
        if account is None:
            display = (request.headers.get(self._display_name_header) or "").strip() or subject
            try:
                account = self._store.create_account(
                    username=subject,
                    display_name=display,
                    password=None,
                    role="member",
                    auth_provider=self.provider_id,
                    external_subject=subject,
                )
            except (AuthStoreError, AccountAlreadyExists):
                return None, False
        if account.get("disabled"):
            return None, False
        return account, False
