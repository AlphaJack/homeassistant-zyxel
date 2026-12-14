"""A reply that is not the expected JSON raises ZyxelConnectionError."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.zyxel.api import (
    ZyxelAuthError,
    ZyxelConnectionError,
    ZyxelDalClient,
)
from custom_components.zyxel.const import DOMAIN

_HTML = ValueError("Expecting value: line 1 column 1 (char 0)")


class _Resp:
    def __init__(self, body: Any, status: int = 200) -> None:
        self.status = status
        self._body = body

    async def __aenter__(self) -> _Resp:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    async def json(self, content_type: str | None = None) -> Any:
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def _session(routes: dict[str, Any]) -> MagicMock:
    """Answer each request with the body of the first route its URL contains."""

    def answer(*args: Any, **kwargs: Any) -> _Resp:
        url = next(a for a in args if isinstance(a, str) and "://" in a)
        return _Resp(next(body for key, body in routes.items() if key in url))

    session = MagicMock()
    session.get.side_effect = answer
    session.post.side_effect = answer
    return session


async def test_read_html_reply() -> None:
    client = ZyxelDalClient(_session({"DAL": _HTML}), "router.test", "u", "p")
    client.sessionkey = "key"
    with pytest.raises(ZyxelConnectionError, match="Unreadable reply"):
        await client.get_object("status")


async def test_read_garbled_encrypted_reply() -> None:
    client = ZyxelDalClient(_session({"DAL": {"no": "envelope"}}), "r.test", "u", "p")
    client.sessionkey = "key"
    client._encryption = True
    with pytest.raises(ZyxelConnectionError, match="Unreadable reply"):
        await client.get_object("status")


async def test_read_non_object_reply() -> None:
    client = ZyxelDalClient(_session({"DAL": ["a", "list"]}), "r.test", "u", "p")
    client.sessionkey = "key"
    with pytest.raises(ZyxelConnectionError, match="Unreadable reply"):
        await client.get_object("status")


@pytest.mark.parametrize(
    ("routes", "message"),
    [
        pytest.param(
            {"GetInfoNoLogin": {}, "getRSAPublickKey": _HTML},
            "Unreadable reply",
            id="html-key",
        ),
        pytest.param(
            {"GetInfoNoLogin": {}, "getRSAPublickKey": {"RSAPublicKey": "garbage"}},
            "Unusable RSA public key",
            id="bad-key",
        ),
        pytest.param(
            {
                "GetInfoNoLogin": {},
                "getRSAPublickKey": {"RSAPublicKey": "None"},
                "UserLogin": _HTML,
            },
            "Unreadable reply",
            id="html-login",
        ),
    ],
)
async def test_login_unreadable(routes: dict[str, Any], message: str) -> None:
    client = ZyxelDalClient(_session(routes), "router.test", "u", "p")
    with pytest.raises(ZyxelConnectionError, match=message):
        await client.login()


async def test_config_flow_shows_cannot_connect(hass: HomeAssistant) -> None:
    """Another web server on the address is reported as cannot_connect."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    session = _session({"GetInfoNoLogin": {}, "getRSAPublickKey": _HTML})
    with patch(
        "custom_components.zyxel.config_flow.async_create_clientsession",
        return_value=session,
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "192.0.2.1", CONF_USERNAME: "u", CONF_PASSWORD: "p"},
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_write_without_rsa_key() -> None:
    """An encrypted session without a key fails cleanly instead of asserting."""
    client = ZyxelDalClient(_session({}), "router.test", "u", "p")
    client.sessionkey = "key"
    client._encryption = True
    with pytest.raises(ZyxelConnectionError, match="No RSA public key"):
        await client.async_set_led(True)


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        pytest.param({"result": "Invalid"}, "Login rejected: Invalid", id="json"),
        pytest.param(_HTML, "Login rejected: HTTP 401", id="html"),
        pytest.param(["a", "list"], "Login rejected: HTTP 401", id="list"),
    ],
)
async def test_rejected_login_reason(reply: Any, message: str) -> None:
    session = _session(
        {"GetInfoNoLogin": {}, "getRSAPublickKey": {"RSAPublicKey": "None"}}
    )
    answer = session.post.side_effect
    session.post.side_effect = lambda *a, **k: (
        _Resp(reply, status=401) if "UserLogin" in a[0] else answer(*a, **k)
    )
    client = ZyxelDalClient(session, "router.test", "u", "p")
    with pytest.raises(ZyxelAuthError, match=message):
        await client.login()
