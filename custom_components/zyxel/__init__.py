"""The Zyxel DSL gateway integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import aiohttp
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_USERNAME,
    Platform,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import ZyxelDalClient
from .const import (
    CONF_RELEASE_SESSION,
    CONF_SCAN_INTERVAL,
    CONF_USE_HTTPS,
    CONF_VERIFY_SSL,
    DEFAULT_RELEASE_SESSION,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_USE_HTTPS,
    DEFAULT_VERIFY_SSL,
)
from .coordinator import ZyxelConfigEntry, ZyxelCoordinator
from .device_tracker import tracker_unique_id

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DEVICE_TRACKER,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_migrate_entry(hass: HomeAssistant, entry: ZyxelConfigEntry) -> bool:
    """Migrate an entry created by an older version."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        # 1.2 scopes device tracker unique IDs, which were the bare MAC.
        @callback
        def _scope_tracker(entity: er.RegistryEntry) -> dict[str, Any] | None:
            if entity.domain != Platform.DEVICE_TRACKER or "_" in entity.unique_id:
                return None
            return {"new_unique_id": tracker_unique_id(entry, entity.unique_id)}

        await er.async_migrate_entries(hass, entry.entry_id, _scope_tracker)
        hass.config_entries.async_update_entry(entry, minor_version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ZyxelConfigEntry) -> bool:
    """Set up Zyxel from a config entry."""
    # A dedicated session with an unsafe cookie jar is required because aiohttp
    # otherwise refuses to store cookies for a bare IP host.
    session = async_create_clientsession(
        hass,
        verify_ssl=entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
        cookie_jar=aiohttp.CookieJar(unsafe=True),
    )
    client = ZyxelDalClient(
        session,
        entry.data[CONF_HOST],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        use_https=entry.data.get(CONF_USE_HTTPS, DEFAULT_USE_HTTPS),
        verify_ssl=entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
    )

    scan_interval = timedelta(
        seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )
    coordinator = ZyxelCoordinator(
        hass,
        entry,
        client,
        scan_interval,
        release_session=entry.options.get(
            CONF_RELEASE_SESSION, DEFAULT_RELEASE_SESSION
        ),
    )
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        # Setup is retried with a new client. Release the session this one may
        # hold, or every retry gets "Duplicated login" until the router expires it.
        await client.logout()
        raise

    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ZyxelConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    coordinator = getattr(entry, "runtime_data", None)
    if unload_ok and coordinator is not None:
        await coordinator.client.logout()
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ZyxelConfigEntry) -> None:
    """Reload the entry when options change (e.g. scan interval)."""
    await hass.config_entries.async_reload(entry.entry_id)
