"""Tests for the dashboard card served by the integration."""

from __future__ import annotations

from collections.abc import Generator
import json
from pathlib import Path
import re
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.upsnap.const import (
    CARD_FILENAME,
    CARD_URL_PATH,
    DATA_CARD_URL,
    DOMAIN,
)
from homeassistant.core import HomeAssistant

from .conftest import ENTRY_DATA

COMPONENT = Path(__file__).parent.parent / "custom_components" / DOMAIN
MANIFEST_VERSION = json.loads((COMPONENT / "manifest.json").read_text())["version"]
CARD_URL = f"{CARD_URL_PATH}/{CARD_FILENAME}?v={MANIFEST_VERSION}"


@pytest.fixture
def frontend(hass: HomeAssistant) -> Generator[dict[str, MagicMock]]:
    """Pretend the frontend and the HTTP server are loaded."""
    hass.config.components.add("frontend")
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    with (
        patch("custom_components.upsnap.add_extra_js_url") as add,
        patch("custom_components.upsnap.remove_extra_js_url") as remove,
    ):
        yield {"add": add, "remove": remove, "http": hass.http}


async def _setup(hass: HomeAssistant, unique_id: str) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=unique_id, data=dict(ENTRY_DATA))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def test_card_file_is_shipped() -> None:
    """The card is part of the integration and declares the same version."""
    card = (COMPONENT / "www" / CARD_FILENAME).read_text()
    match = re.search(r'const CARD_VERSION = "([^"]+)"', card)
    assert match, "CARD_VERSION not found"
    assert match.group(1) == MANIFEST_VERSION
    assert 'customElements.define("upsnap-card"' in card
    # Defined only after the frontend has replaced window.customElements with its
    # scoped registry polyfill: defined before, the card would be lost.
    assert "whenFrontendReady(defineCard);" in card
    assert not re.search(r"^customElements\.define", card, re.MULTILINE)
    # Entity data must only reach the DOM through textContent.
    assert not re.search(r"\.(innerHTML|outerHTML)\b|insertAdjacentHTML", card)


async def test_card_not_loaded_without_frontend(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Without a frontend nothing is registered."""
    assert DATA_CARD_URL not in hass.data


async def test_card_loaded_and_removed(
    hass: HomeAssistant, mock_client: MagicMock, frontend: dict[str, MagicMock]
) -> None:
    """The card is served and loaded with the entry, and removed with it."""
    entry = await _setup(hass, "first")

    frontend["http"].async_register_static_paths.assert_awaited_once()
    (config,) = frontend["http"].async_register_static_paths.await_args.args[0]
    assert config.url_path == CARD_URL_PATH
    assert (Path(config.path) / CARD_FILENAME).is_file()
    frontend["add"].assert_called_once_with(hass, CARD_URL)

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    frontend["remove"].assert_called_once_with(hass, CARD_URL)
    assert DATA_CARD_URL not in hass.data

    # Loading it again reuses the static path, which can be registered only once.
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    frontend["http"].async_register_static_paths.assert_awaited_once()
    assert frontend["add"].call_count == 2

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_card_kept_while_another_entry_is_loaded(
    hass: HomeAssistant, mock_client: MagicMock, frontend: dict[str, MagicMock]
) -> None:
    """The card stays loaded until the last UpSnap entry is unloaded."""
    first = await _setup(hass, "first")
    second = await _setup(hass, "second")
    frontend["add"].assert_called_once_with(hass, CARD_URL)

    assert await hass.config_entries.async_unload(first.entry_id)
    await hass.async_block_till_done()
    frontend["remove"].assert_not_called()

    assert await hass.config_entries.async_unload(second.entry_id)
    await hass.async_block_till_done()
    frontend["remove"].assert_called_once_with(hass, CARD_URL)
