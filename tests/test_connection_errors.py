"""An unreachable router raises ZyxelConnectionError from every request."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import aiohttp
import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.zyxel.api import ZyxelConnectionError, ZyxelDalClient
from custom_components.zyxel.const import DOMAIN

_ERRORS = [
    pytest.param(aiohttp.ClientConnectionError("refused"), "refused", id="refused"),
    pytest.param(TimeoutError(), "Timeout", id="timeout"),
]


class _Failing:
    """A request whose response never arrives."""

    def __init__(self, err: Exception) -> None:
        self._err = err

    async def __aenter__(self) -> None:
        raise self._err

    async def __aexit__(self, *exc: object) -> None:
        return None


def _session(err: Exception) -> MagicMock:
    session = MagicMock()
    for method in ("get", "post", "request"):
        getattr(session, method).side_effect = lambda *a, **k: _Failing(err)
    return session


def _client(err: Exception, sessionkey: str | None = "key") -> ZyxelDalClient:
    client = ZyxelDalClient(_session(err), "router.test", "user", "pw")
    client.sessionkey = sessionkey
    return client


@pytest.mark.parametrize(("err", "message"), _ERRORS)
async def test_login_preflight(err: Exception, message: str) -> None:
    with pytest.raises(ZyxelConnectionError, match=message):
        await _client(err, sessionkey=None).login()


@pytest.mark.parametrize(("err", "message"), _ERRORS)
async def test_read(err: Exception, message: str) -> None:
    with pytest.raises(ZyxelConnectionError, match=message):
        await _client(err).get_object("status")


@pytest.mark.parametrize(("err", "message"), _ERRORS)
async def test_write(err: Exception, message: str) -> None:
    with pytest.raises(ZyxelConnectionError, match=message):
        await _client(err).async_set_led(True)


@pytest.mark.parametrize(("err", "message"), _ERRORS)
async def test_reboot(err: Exception, message: str) -> None:
    with pytest.raises(ZyxelConnectionError, match=message):
        await _client(err).async_reboot()


@pytest.mark.parametrize(("err", "message"), _ERRORS)
async def test_config_flow_shows_cannot_connect(
    hass: HomeAssistant, err: Exception, message: str
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(
        "custom_components.zyxel.config_flow.async_create_clientsession",
        return_value=_session(err),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "192.0.2.1", CONF_USERNAME: "u", CONF_PASSWORD: "p"},
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


@pytest.mark.parametrize(("err", "message"), _ERRORS)
async def test_logout_is_best_effort(err: Exception, message: str) -> None:
    """Logout never raises, so it cannot mask the error that led to it."""
    client = _client(err)
    await client.logout()
    assert client.sessionkey is None
