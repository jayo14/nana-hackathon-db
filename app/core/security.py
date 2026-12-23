import hmac
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader

from app.core.config import Settings, get_settings
from app.models.enums import Role

_ORDER = [Role.READER, Role.RESEARCHER, Role.REVIEWER, Role.ADMIN]
_header = APIKeyHeader(name="X-API-Key", auto_error=False)


@dataclass(frozen=True)
class Principal:
    name: str
    role: Role

    def can(self, role: Role) -> bool:
        return _ORDER.index(self.role) >= _ORDER.index(role)


def parse_keys(spec: str) -> list[tuple[str, Principal]]:
    """Parse "name:role:key,..." entries. A malformed entry is a startup error."""
    keys = []
    for entry in filter(None, (e.strip() for e in spec.split(","))):
        parts = entry.split(":", 2)
        if len(parts) != 3 or not all(parts):
            raise ValueError("NHI_API_KEYS entries must look like name:role:key")
        name, role, key = parts
        keys.append((key, Principal(name, Role(role))))
    return keys


def get_principal(
    api_key: str | None = Depends(_header), settings: Settings = Depends(get_settings)
) -> Principal:
    if api_key:
        for key, principal in parse_keys(settings.api_keys):
            if hmac.compare_digest(api_key.encode(), key.encode()):
                return principal
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or unknown API key")


def require(role: Role) -> Callable[..., Principal]:
    def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.can(role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires the {role} role")
        return principal

    return dependency
