from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    API_TIMEOUT,
    CONF_AGENT_URL,
    CONF_MEDIA_PLAYER,
    CONF_SATELLITE,
    CONF_THINKING_SOUND,
    DEFAULT_AGENT_URL,
    DEFAULT_THINKING_SOUND,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_AGENT_URL, default=DEFAULT_AGENT_URL): str,
        vol.Optional(CONF_SATELLITE, default=""): str,
        vol.Optional(CONF_MEDIA_PLAYER, default=""): str,
        vol.Optional(CONF_THINKING_SOUND, default=DEFAULT_THINKING_SOUND): str,
    }
)


class PieAssistantConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            url = user_input[CONF_AGENT_URL].rstrip("/")
            session = async_get_clientsession(self.hass)
            try:
                async with session.get(
                    f"{url}/health",
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as resp:
                    if resp.status != 200:
                        errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Could not reach Pie Assistant at %s", url)
                errors["base"] = "cannot_connect"

            if not errors:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Pie Assistant", data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_SCHEMA,
            errors=errors,
        )