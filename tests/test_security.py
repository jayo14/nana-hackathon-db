import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.core.security import get_principal, parse_keys, require
from app.models.enums import Role

SETTINGS = Settings(api_keys="nana:reader:r-key,ada:reviewer:v-key")


def test_known_key_resolves_to_its_role():
    assert get_principal("r-key", SETTINGS).role is Role.READER


@pytest.mark.parametrize("key", [None, "", "wrong"])
def test_unknown_key_is_rejected(key):
    with pytest.raises(HTTPException) as err:
        get_principal(key, SETTINGS)
    assert err.value.status_code == 401


def test_no_configured_keys_means_no_access():
    with pytest.raises(HTTPException):
        get_principal("anything", Settings(api_keys=""))


def test_reader_cannot_use_researcher_endpoints():
    with pytest.raises(HTTPException) as err:
        require(Role.RESEARCHER)(get_principal("r-key", SETTINGS))
    assert err.value.status_code == 403


def test_malformed_entry_is_an_error():
    with pytest.raises(ValueError):
        parse_keys("nana:reader")
