"""The UpSnap integration."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    CONF_PASSWORD,
    CONF_URL,
    CONF_USERNAME,
    CONF_VERIFY_SSL,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.loader import async_get_integration

from .api import UpSnapClient
from .const import (
    CARD_FILENAME,
    CARD_URL_PATH,
    DATA_CARD_STATIC,
    DATA_CARD_URL,
    DOMAIN,
)
from .coordinator import UpSnapConfigEntry, UpSnapCoordinator, no_devices_issue_id

PLATFORMS: list[Platform] = [Platform.BUTTON, Platform.SENSOR, Platform.SWITCH]


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the dashboard card and load it in the frontend.

    The card ships inside the integration, so it is updated with it and nothing
    has to be copied to ``/config/www`` or added as a resource by hand. The
    version in the URL makes browsers fetch the new file after an update.
    """
    if DATA_CARD_URL in hass.data:
        return
    if "frontend" not in hass.config.components or hass.http is None:
        # Installations without the frontend have nothing to extend.
        return
    if DATA_CARD_STATIC not in hass.data:
        # A static path can be registered only once per run, so it outlives the
        # entries. It only serves the card file.
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL_PATH, str(Path(__file__).parent / "www"))]
        )
        hass.data[DATA_CARD_STATIC] = True
    integration = await async_get_integration(hass, DOMAIN)
    url = f"{CARD_URL_PATH}/{CARD_FILENAME}?v={integration.version}"
    add_extra_js_url(hass, url)
    hass.data[DATA_CARD_URL] = url


def _unregister_card_if_unused(hass: HomeAssistant, entry: UpSnapConfigEntry) -> None:
    """Stop loading the card when the last UpSnap entry is unloaded."""
    if DATA_CARD_URL not in hass.data:
        return
    if any(
        other.entry_id != entry.entry_id and other.state is ConfigEntryState.LOADED
        for other in hass.config_entries.async_entries(DOMAIN)
    ):
        return
    remove_extra_js_url(hass, hass.data.pop(DATA_CARD_URL))


async def async_setup_entry(hass: HomeAssistant, entry: UpSnapConfigEntry) -> bool:
    """Set up UpSnap from a config entry."""
    session = async_get_clientsession(
        hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, True)
    )
    client = UpSnapClient(
        session,
        entry.data[CONF_URL],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    coordinator = UpSnapCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    await _async_register_card(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: UpSnapConfigEntry) -> bool:
    """Unload a config entry."""
    ir.async_delete_issue(hass, DOMAIN, no_devices_issue_id(entry))
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        _unregister_card_if_unused(hass, entry)
    return unloaded


async def _async_reload_entry(hass: HomeAssistant, entry: UpSnapConfigEntry) -> None:
    """Reload after the options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: UpSnapConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow removing devices that no longer exist in UpSnap."""
    return not any(
        domain == DOMAIN and device_id in entry.runtime_data.data
        for domain, device_id in device_entry.identifiers
    )
