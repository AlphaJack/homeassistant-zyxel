"""Personal identifiers stay out of entity state and attributes."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zyxel.const import DOMAIN

from .test_diagnostics import DATA, SNAP


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    with (
        patch("custom_components.zyxel.api.ZyxelDalClient.login", new=AsyncMock()),
        patch("custom_components.zyxel.api.ZyxelDalClient.logout", new=AsyncMock()),
        patch(
            "custom_components.zyxel.api.ZyxelDalClient.async_get_status",
            new=AsyncMock(return_value=SNAP),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def test_voip_line_hides_phone_number(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=DATA)
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    entity_id = er.async_get(hass).async_get_entity_id(
        "binary_sensor", DOMAIN, "S1_voip_line_1"
    )
    state = hass.states.get(entity_id)
    assert state is not None
    assert "390000000" not in str(state.attributes)
    assert "number" not in state.attributes


_IDS = ("INTF_IMEI", "USIM_IMSI", "USIM_ICCID", "Passthru_MacAddr")


async def test_no_cellular_identifier_sensors(hass: HomeAssistant) -> None:
    """Identifier sensors are not offered, and ones enabled earlier are removed."""
    entry = MockConfigEntry(domain=DOMAIN, data=DATA)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "sensor", DOMAIN, "S1_cell_INTF_IMEI", config_entry=entry
    )
    await _setup(hass, entry)

    assert registry.async_get(old.entity_id) is None
    for key in _IDS:
        assert registry.async_get_entity_id("sensor", DOMAIN, f"S1_cell_{key}") is None
