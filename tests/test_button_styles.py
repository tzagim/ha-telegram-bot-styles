"""Tests for the button styles this repo adds to telegram_bot.

scripts/run_tests.py copies this file next to Home Assistant's own
telegram_bot tests, whose fixtures it uses. Nothing is sent to Telegram.
"""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.loader import async_get_integration
from pytest_homeassistant.common import MockConfigEntry

from custom_components.telegram_bot import bot
from custom_components.telegram_bot.const import DOMAIN


@pytest.fixture
async def loaded_bot(
    hass: HomeAssistant,
    mock_broadcast_config_entry: MockConfigEntry,
    mock_external_calls: None,
) -> None:
    """Set up the integration in a real Home Assistant."""
    mock_broadcast_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_broadcast_config_entry.entry_id)
    await hass.async_block_till_done()


async def _send(hass: HomeAssistant, keyboard: list[Any]) -> list[list[dict[str, Any]]]:
    """Send a message and return the keyboard handed to the Telegram library."""
    await hass.services.async_call(
        DOMAIN,
        "send_message",
        {"message": "hi", "chat_id": 123456, "inline_keyboard": keyboard},
        blocking=True,
        return_response=True,
    )
    markup = bot.Bot.send_message.call_args.kwargs["reply_markup"]
    return markup.to_dict()["inline_keyboard"]


async def test_patched_integration_is_loaded(
    hass: HomeAssistant, loaded_bot: None
) -> None:
    """Without this, the tests could pass against Home Assistant's own copy."""
    integration = await async_get_integration(hass, DOMAIN)
    assert not integration.is_built_in


@pytest.mark.parametrize("style", ["primary", "success", "danger"])
async def test_style_reaches_telegram(
    hass: HomeAssistant, loaded_bot: None, style: str
) -> None:
    """Both callback and link buttons keep their style."""
    row = [
        {"text": "Yes", "callback_data": "/yes", "style": style},
        {"text": "Docs", "url": "https://example.com", "style": style},
    ]
    assert await _send(hass, [row]) == [row]


async def test_styled_and_official_formats_together(
    hass: HomeAssistant, loaded_bot: None
) -> None:
    """The official formats still work, also next to a styled button."""
    assert await _send(
        hass,
        [
            [["Old", "/old"], {"text": "New", "callback_data": "/new"}],
            "Text:/text",
        ],
    ) == [
        [
            {"text": "Old", "callback_data": "/old"},
            {"text": "New", "callback_data": "/new"},
        ],
        [{"text": "Text", "callback_data": "/text"}],
    ]


@pytest.mark.parametrize(
    ("button", "error"),
    [
        (
            {"text": "A", "callback_data": "/a", "style": "pink"},
            "invalid_inline_keyboard_style",
        ),
        ({"text": "A"}, "invalid_inline_keyboard_button"),
        ({"callback_data": "/a"}, "invalid_inline_keyboard_button"),
        (
            {"text": "A", "callback_data": "/a", "url": "https://example.com"},
            "invalid_inline_keyboard_button",
        ),
    ],
)
async def test_invalid_button_is_refused(
    hass: HomeAssistant, loaded_bot: None, button: dict[str, str], error: str
) -> None:
    """A wrong button gives a clear error instead of a broken message."""
    with pytest.raises(ServiceValidationError) as err:
        await _send(hass, [[button]])
    assert err.value.translation_key == error
