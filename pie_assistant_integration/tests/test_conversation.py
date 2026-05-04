import sys
import unittest
from unittest.mock import MagicMock

# Mock Home Assistant before importing conversation
ha_mock = MagicMock()
sys.modules['homeassistant'] = ha_mock
sys.modules['homeassistant.components'] = ha_mock
sys.modules['homeassistant.helpers'] = ha_mock
sys.modules['homeassistant.config_entries'] = ha_mock
sys.modules['homeassistant.core'] = ha_mock
sys.modules['homeassistant.helpers.aiohttp_client'] = ha_mock
sys.modules['homeassistant.helpers.entity_platform'] = ha_mock
sys.modules['homeassistant.helpers.entity_registry'] = ha_mock
sys.modules['homeassistant.helpers.device_registry'] = ha_mock
sys.modules['homeassistant.helpers.area_registry'] = ha_mock

# Now we can safely import our local module
import os
current_dir = os.path.dirname(os.path.abspath(__file__))
root_dir = os.path.abspath(os.path.join(current_dir, '../../..'))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from custom_components.pie_assistantv3.conversation import normalize, extract_action, contains_phrase, extract_todo_content

class TestConversation(unittest.TestCase):
    
    def test_todo_extraction(self):
        # Forward pattern
        item, list_name = extract_todo_content("add milk to my shopping list")
        self.assertEqual(item, "milk")
        self.assertEqual(list_name, "shopping list")
        
        # Reverse pattern
        item, list_name = extract_todo_content("i have a meeting at 5 add this to my notes")
        self.assertEqual(item, "i have a meeting at 5")
        self.assertEqual(list_name, "notes")
        
        # Simple fallback
        item, list_name = extract_todo_content("add bread")
        self.assertEqual(item, "bread")
        self.assertEqual(list_name, "shopping list") # Default

    def test_normalize_function(self):
        # Should lowercase, strip punctuation, and handle standard aliases
        self.assertEqual(normalize(" Turn On the Lights! "), "turn on the lights")
        self.assertEqual(normalize("Switch On AC"), "turn on ac")
        self.assertEqual(normalize("Please SWITCH OFF the TV"), "please turn off the tv")
        
    def test_extract_action_function(self):
        # Should successfully pair normalized phrases to the correct intent type
        self.assertEqual(extract_action("Can you turn on the desk lamp"), "TurnOn")
        self.assertEqual(extract_action("Dim the main lights to 50%"), "SetBrightness")
        self.assertEqual(extract_action("Set temperature to 22 degrees"), "SetTemperature")
        self.assertEqual(extract_action("Lock the front door"), "Lock")
        
        # Unrecognized logic
        self.assertIsNone(extract_action("Just saying hello!"))

    def test_ambiguity_handling(self):
        from custom_components.pie_assistantv3.conversation import EntityMatcher, HAEntity
        
        entities = [
            HAEntity(entity_id="light.lamp_1", domain="light", display_name="table lamp", area="bedroom"),
            HAEntity(entity_id="light.lamp_2", domain="light", display_name="table lamp", area="living room"),
        ]
        matcher = EntityMatcher(entities)
        
        # We search for "table lamp" without specifying area
        entity, info = matcher.match("turn on table lamp")
        
        self.assertIsNone(entity)
        self.assertEqual(info["reason"], "ambiguous_name_match")
        self.assertEqual(len(info["candidates"]), 2)

if __name__ == '__main__':
    unittest.main()
