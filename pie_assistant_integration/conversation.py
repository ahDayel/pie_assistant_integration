from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Tuple

import aiohttp

from homeassistant.components import conversation
from homeassistant.helpers import intent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import area_registry as ar

from .const import (
    API_TIMEOUT,
    CONF_AGENT_URL,
    CONF_MEDIA_PLAYER,
    CONF_SATELLITE,
    CONF_THINKING_SOUND,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# =========================================================
# CONSTANTS & HELPERS
# =========================================================
DOMAIN_KEYWORDS = {
    "light": ["light", "lights", "lamp", "lamps", "bulb", "bulbs"],
    "switch": ["switch", "plug", "outlet", "socket"],
    "fan": ["fan", "fans"],
    "climate": ["ac", "air conditioner", "heater", "thermostat", "temperature"],
    "cover": ["curtain", "curtains", "blind", "blinds", "window", "garage door", "cover"],
    "lock": ["lock", "door lock"],
    "media_player": ["tv", "television", "speaker", "music", "media"],
    "humidifier": ["humidifier", "dehumidifier"],
    "vacuum": ["vacuum", "roomba"],
    "scene": ["scene"],
    "script": ["routine", "script"],
    "todo": ["shopping list", "notes", "tasks", "to do", "list"],
}

ACTION_PATTERNS = [
    ("SetBrightness", ["brightness", "dim", "brighten"]),
    ("SetTemperature", ["set temperature", "temperature", "degrees"]),
    ("SetHumidity", ["humidity"]),
    ("TurnOn", ["turn on", "on"]),
    ("TurnOff", ["turn off", "off"]),
    ("OpenCover", ["open"]),
    ("CloseCover", ["close"]),
    ("Lock", ["lock"]),
    ("Unlock", ["unlock"]),
]

GENERIC_NAME_WORDS = {
    "light", "lights", "lamp", "lamps", "bulb", "bulbs",
    "switch", "plug", "outlet", "socket",
    "fan", "fans",
    "ac", "heater", "thermostat", "temperature",
    "tv", "television", "speaker", "music", "media",
    "cover", "curtain", "curtains", "blind", "blinds", "window",
    "lock", "door lock",
    "humidifier", "dehumidifier",
    "vacuum", "roomba",
    "scene", "routine", "script",
}

SERVICE_MAP = {
    "TurnOn": {
        "light": ("light", "turn_on"),
        "switch": ("switch", "turn_on"),
        "fan": ("fan", "turn_on"),
        "climate": ("climate", "turn_on"),
        "humidifier": ("humidifier", "turn_on"),
        "media_player": ("media_player", "turn_on"),
        "scene": ("scene", "turn_on"),
        "script": ("script", "turn_on"),
    },
    "TurnOff": {
        "light": ("light", "turn_off"),
        "switch": ("switch", "turn_off"),
        "fan": ("fan", "turn_off"),
        "climate": ("climate", "turn_off"),
        "humidifier": ("humidifier", "turn_off"),
        "media_player": ("media_player", "turn_off"),
    },
    "OpenCover": {
        "cover": ("cover", "open_cover"),
    },
    "CloseCover": {
        "cover": ("cover", "close_cover"),
    },
    "Lock": {
        "lock": ("lock", "lock"),
    },
    "Unlock": {
        "lock": ("lock", "unlock"),
    },
    "SetBrightness": {
        "light": ("light", "turn_on"),
    },
    "SetTemperature": {
        "climate": ("climate", "set_temperature"),
    },
    "SetHumidity": {
        "humidifier": ("humidifier", "set_humidity"),
    },
    "AddTodoItem": {
        "todo": ("todo", "add_item"),
    },
}

def normalize(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    replacements = {
        "switch on": "turn on",
        "switch off": "turn off",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    text = re.sub(r"\s+", " ", text).strip()
    return text

def contains_phrase(text: str, phrase: str) -> bool:
    text = normalize(text)
    phrase = normalize(phrase)
    if not phrase:
        return False
    return bool(re.search(r"\b" + re.escape(phrase) + r"\b", text))

def extract_number(text: str) -> Optional[float]:
    match = re.search(r"(\d+(?:\.\d+)?)", normalize(text))
    if match:
        return float(match.group(1))
    return None

def extract_action(user_input: str) -> Optional[str]:
    text = normalize(user_input)
    for intent, patterns in ACTION_PATTERNS:
        for pattern in patterns:
            if contains_phrase(text, pattern):
                return intent
    return None

def extract_requested_domain(user_input: str) -> Optional[str]:
    text = normalize(user_input)
    for domain, keywords in DOMAIN_KEYWORDS.items():
        for kw in keywords:
            if contains_phrase(text, kw):
                return domain
    return None

def extract_requested_area(user_input: str, known_areas: List[str]) -> Optional[str]:
    text = normalize(user_input)
    for area in sorted(known_areas, key=len, reverse=True):
        if contains_phrase(text, area):
            return area
    return None

def is_generic_name(name: str) -> bool:
    return normalize(name) in GENERIC_NAME_WORDS

def extract_todo_content(text: str) -> Optional[Tuple[str, str]]:
    """
    Tries to extract (item, list_name) from phrases like:
    - add {item} to {list}
    - {item} add this to {list}
    """
    text = normalize(text)
    
    # 1. Forward Pattern: (add|put) {item} (to|in) [my] {list}
    # Matches: "add milk to my shopping list", "put meeting at 5 in notes"
    fwd_match = re.search(r"^(?:add|put)\s+(.+?)\s+(?:to|in)\s+(?:my\s+)?(.+)$", text)
    if fwd_match:
        return fwd_match.group(1).strip(), fwd_match.group(2).strip()
    
    # 2. Reverse Pattern: {item} (add|put) (this|that) (to|in) [my] {list}
    # Matches: "milk add this to shopping list", "meeting at 5 put that in my notes"
    rev_match = re.search(r"^(.+?)\s+(?:add|put)\s+(?:this|that)\s+(?:to|in)\s+(?:my\s+)?(.+)$", text)
    if rev_match:
        return rev_match.group(1).strip(), rev_match.group(2).strip()

    # 3. Simple Fallback: add {item}
    # Matches: "add milk" (assumes it might be a todo if no other intent matched)
    if text.startswith("add ") or text.startswith("put "):
        item = re.sub(r"^(add|put)\s+", "", text).strip()
        return item, "shopping list" # Default list

    return None

@dataclass
class HAEntity:
    entity_id: str
    domain: str
    area: str = ""
    aliases: List[str] = field(default_factory=list)
    original_name: str = ""
    display_name: str = ""
    device_name: str = ""
    hidden: bool = False

    def object_id_words(self) -> str:
        return self.entity_id.split(".", 1)[1].replace("_", " ")

class EntityMatcher:
    def __init__(self, entities: List[HAEntity]):
        self.entities = [e for e in entities if not e.hidden]
        self.known_areas = sorted({e.area for e in self.entities if e.area})

    def match(self, user_input: str) -> Tuple[Optional[HAEntity], Dict]:
        text = normalize(user_input)
        requested_domain = extract_requested_domain(text)
        requested_area = extract_requested_area(text, self.known_areas)

        candidates = list(self.entities)

        if requested_domain:
            domain_filtered = [e for e in candidates if e.domain == requested_domain]
            if domain_filtered:
                candidates = domain_filtered

        if requested_area:
            area_filtered = [e for e in candidates if e.area == requested_area]
            if area_filtered:
                candidates = area_filtered

        # Step 2: alias-first
        alias_hits = []
        for ent in candidates:
            hits = []
            for alias in ent.aliases:
                alias_n = normalize(alias)
                if alias_n and not is_generic_name(alias_n) and contains_phrase(text, alias_n):
                    hits.append(alias_n)
            if hits:
                score = 200 + len(hits) * 20
                alias_hits.append((score, ent, [f"alias:{h}" for h in hits]))

        alias_hits.sort(key=lambda x: x[0], reverse=True)

        if len(alias_hits) == 1:
            return alias_hits[0][1], {"reason": "matched_by_alias"}
        if len(alias_hits) > 1:
            return None, {
                "reason": "ambiguous_alias_match",
                "candidates": [ent for _, ent, _ in alias_hits[:3]]
            }

        # Step 3: names
        name_hits = []
        for ent in candidates:
            score = 0
            why = []
            for name in [ent.display_name, ent.original_name, ent.device_name]:
                name_n = normalize(name)
                if name_n and not is_generic_name(name_n) and contains_phrase(text, name_n):
                    score += 90
            object_id = normalize(ent.object_id_words())
            if object_id and contains_phrase(text, object_id):
                score += 50
            if requested_domain and ent.domain == requested_domain:
                score += 10
            if requested_area and ent.area == requested_area:
                score += 10
            if score > 0:
                name_hits.append((score, ent, why))

        name_hits.sort(key=lambda x: x[0], reverse=True)

        if len(name_hits) == 1:
            return name_hits[0][1], {"reason": "matched_by_name"}
        if len(name_hits) > 1:
            if len(name_hits) >= 2 and (name_hits[0][0] - name_hits[1][0] >= 20):
                return name_hits[0][1], {"reason": "matched_by_best_name"}
            return None, {
                "reason": "ambiguous_name_match",
                "candidates": [ent for _, ent, _ in name_hits[:3]]
            }

        # Step 4: fallback
        if len(candidates) == 1:
            return candidates[0], {"reason": "matched_by_area_domain_only"}

        return None, {"reason": "no_match"}


def build_service_payload(entity: HAEntity, intent_type: str, user_input: str) -> Tuple[Optional[Tuple[str, str]], Optional[Dict]]:
    if intent_type not in SERVICE_MAP:
        return None, None
    domain_map = SERVICE_MAP[intent_type]
    if entity.domain not in domain_map:
        return None, None
    
    service_domain, service_name = domain_map[entity.domain]
    payload: Dict = {"entity_id": entity.entity_id}

    if intent_type == "SetBrightness":
        val = extract_number(user_input)
        payload["brightness_pct"] = int(val) if val is not None else 50
    if intent_type == "SetTemperature":
        val = extract_number(user_input)
        if val is None:
            return None, None
        payload["temperature"] = float(val)
    if intent_type == "SetHumidity":
        val = extract_number(user_input)
        if val is None:
            return None, None
        payload["humidity"] = float(val)
        
    if intent_type == "AddTodoItem":
        # item is passed in user_input for this specific case (hacked for simplicity here)
        payload["item"] = user_input 
        
    return (service_domain, service_name), payload


# =========================================================
# CONVERSATION AGENT
# =========================================================
async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([PieConversationAgent(hass, entry)])


class PieConversationAgent(conversation.ConversationEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}"

    @property
    def name(self) -> str:
        return self.entry.title

    @property
    def supported_languages(self) -> list[str] | str:
        return "*"

    def _get_entities(self) -> List[HAEntity]:
        ent_reg = er.async_get(self.hass)
        dev_reg = dr.async_get(self.hass)
        area_reg = ar.async_get(self.hass)

        areas = {area.id: normalize(area.name) for area in area_reg.areas.values()}
        devices = {}
        for dev in dev_reg.devices.values():
            d_name = dev.name_by_user or dev.name or ""
            a_name = areas.get(dev.area_id, "")
            devices[dev.id] = {"area": a_name, "device_name": normalize(d_name)}

        entities = []
        for entry in ent_reg.entities.values():
            if entry.disabled_by:
                continue
                
            domain = entry.domain
            a_name = areas.get(entry.area_id, "")
            d_ref = devices.get(entry.device_id, {})
            device_name = d_ref.get("device_name", "")
            if not a_name:
                a_name = d_ref.get("area", "")

            aliases = [normalize(a) for a in (entry.aliases or [])]
            original_name = normalize(entry.original_name or "")
            display_name = normalize(entry.name or "")
            hidden = bool(entry.hidden_by)

            entities.append(HAEntity(
                entity_id=entry.entity_id,
                domain=domain,
                area=a_name,
                aliases=aliases,
                original_name=original_name,
                display_name=display_name,
                device_name=device_name,
                hidden=hidden,
            ))
        return entities

    async def _wait_for_satellite_idle(self, satellite: str) -> None:
        for _ in range(120):
            state = self.hass.states.get(satellite)
            if state and state.state == "idle":
                return
            await asyncio.sleep(0.5)

    async def _announce(self, satellite: str, message: str) -> None:
        try:
            await self.hass.services.async_call(
                "assist_satellite",
                "announce",
                {"entity_id": satellite, "message": message},
                blocking=False,
            )
        except Exception:
            _LOGGER.warning("Could not announce on satellite %s", satellite)
            return
        await self._wait_for_satellite_idle(satellite)

    async def _loop_thinking_sound(
        self, media_player: str, sound_url: str, stop_event: asyncio.Event
    ) -> None:
        while not stop_event.is_set():
            try:
                await self.hass.services.async_call(
                    "media_player",
                    "play_media",
                    {
                        "entity_id": media_player,
                        "media_content_id": sound_url,
                        "media_content_type": "music",
                    },
                    blocking=False,
                )
            except Exception:
                pass
            await asyncio.sleep(1.8)

    async def _call_backend(self, text: str) -> str:
        session = async_get_clientsession(self.hass)
        base_url = self.entry.data[CONF_AGENT_URL].rstrip("/")

        try:
            async with session.post(
                f"{base_url}/ask",
                json={"text": text},
                timeout=aiohttp.ClientTimeout(total=API_TIMEOUT),
            ) as resp:
                resp.raise_for_status()
                data = await resp.json()
                reply = data.get("reply", "").strip()
                if reply:
                    return reply
        except Exception:
            pass
        return "Sorry, I couldn't reach the Pie Assistant service."

    async def _search_and_announce(self, text: str, satellite: str) -> None:
        media_player = self.entry.data.get(CONF_MEDIA_PLAYER, "").strip()
        thinking_sound = self.entry.data.get(CONF_THINKING_SOUND, "").strip()

        await self._wait_for_satellite_idle(satellite)
        backend_task = asyncio.create_task(self._call_backend(text))
        stop_event = asyncio.Event()
        if media_player and thinking_sound:
            asyncio.create_task(self._loop_thinking_sound(media_player, thinking_sound, stop_event))

        speech = await backend_task
        stop_event.set()
        if media_player:
            try:
                await self.hass.services.async_call("media_player", "media_stop", {"entity_id": media_player}, blocking=False)
            except:
                pass

        await self._announce(satellite, speech)

    async def _process_nlu(self, text: str) -> Optional[str]:
        """Try parsing via Native NLU and firing the intent. Returns spoken text if successful."""
        # --- 1. TRY TODO EXTRACTION FIRST ---
        todo_info = extract_todo_content(text)
        if todo_info:
            item, list_keyword = todo_info
            entities = self._get_entities()
            # Filter for todo entities
            todo_entities = [e for e in entities if e.domain == "todo"]
            matcher = EntityMatcher(todo_entities)
            
            # Try matching the list name
            entity, info = matcher.match(list_keyword)
            
            if entity:
                try:
                    await self.hass.services.async_call("todo", "add_item", {"entity_id": entity.entity_id, "item": item}, blocking=True)
                    return f"Added {item} to your {entity.display_name or entity.original_name or list_keyword}."
                except Exception as e:
                    _LOGGER.error(f"Failed to add todo item: {e}")
                    return f"Sorry, I couldn't add {item} to the list."

        # --- 2. REGULAR DEVICE INTENTS ---
        intent_type = extract_action(text)
        if not intent_type:
            return None
            
        entities = self._get_entities()
        matcher = EntityMatcher(entities)
        entity, info = matcher.match(text)
        
        if not entity:
            reason = info.get("reason")
            candidates = info.get("candidates", [])
            
            if reason in ["ambiguous_alias_match", "ambiguous_name_match"] and candidates:
                # Build a helpful response suggesting the first few candidates
                names = []
                for c in candidates:
                    c_name = c.display_name or c.original_name or c.device_name or c.object_id_words()
                    c_name = c_name.title()
                    if c.area:
                        names.append(f"{c_name} in {c.area.title()}")
                    else:
                        names.append(c_name)
                
                suggestion = " or ".join(names[:2])
                return f"I didn't find a device with this name. Do you mean {suggestion}?"

            return None
            
        service_info, payload = build_service_payload(entity, intent_type, text)
        if not service_info or not payload:
            return None
            
        service_domain, service_name = service_info
        
        try:
            await self.hass.services.async_call(
                service_domain, service_name, payload, blocking=True
            )
            # Make a nice human response
            friendly_name = entity.display_name or entity.original_name or entity.device_name or entity.object_id_words()
            friendly_name = friendly_name.title()
            
            # Format the intent beautifully
            formatted_intent = re.sub(r'([A-Z])', r' \1', intent_type).strip() 
            return f"Okay, I will {formatted_intent.lower()} for {friendly_name}."
        except Exception as e:
            _LOGGER.error(f"Failed to execute local NLU service: {e}")
            return f"Sorry, I failed to execute the command for {entity.entity_id}."

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        
        text = user_input.text
        satellite = self.entry.data.get(CONF_SATELLITE, "").strip()
        
        # 1. TRY NATIVE NLU PIPELINE
        nlu_speech = await self._process_nlu(text)
        
        if nlu_speech:
            speech = nlu_speech
        else:
            # 2. NO NLU INTENT DETECTED -> DEFER TO RAG PIE-ASSISTANT
            if satellite:
                asyncio.create_task(self._search_and_announce(text, satellite))
                speech = f"Searching for {text}"
            else:
                speech = await self._call_backend(text)

        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=user_input.agent_id, content=speech)
        )

        response = intent.IntentResponse(language=user_input.language)
        response.async_set_speech(speech)

        return conversation.ConversationResult(
            response=response,
            conversation_id=user_input.conversation_id,
            continue_conversation=False,
        )