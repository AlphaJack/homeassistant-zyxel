"""Personal identifiers stay out of entity state and attributes."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zyxel.const import DOMAIN

from .test_diagnostics import DATA, SNAP


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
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
    await _setup(hass, entry)
    entity_id = er.async_get(hass).async_get_entity_id(
        "binary_sensor", DOMAIN, "S1_voip_line_1"
    )
    state = hass.states.get(entity_id)
    assert state is not None
    assert "390000000" not in str(state.attributes)
    assert "number" not in state.attributes
