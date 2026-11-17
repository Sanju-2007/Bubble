"""Unit tests for the sub-millisecond fast intent router."""

import unittest
from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.actions.registry import ActionRegistry
from prixy.brain.fast_router import FastIntentRouter


class DummyAction(BaseAction):
    def __init__(self, name: str, risk: RiskLevel = RiskLevel.LOW, requires_confirm: bool = False):
        self._name = name
        self._risk = risk
        self._requires_confirm = requires_confirm

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return f"Dummy action {self._name}"

    @property
    def risk_level(self) -> RiskLevel:
        return self._risk

    @property
    def requires_confirmation(self) -> bool:
        return self._requires_confirm

    def get_parameters_schema(self) -> dict:
        return {"type": "object", "properties": {}}

    async def execute(self, params: dict, context: ActionContext) -> ActionResult:
        return ActionResult.ok(data=params, message=f"{self._name} executed")


class TestFastIntentRouter(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.registry = ActionRegistry(enforce_confirmation=False)
        self.registry.register(DummyAction("control_music"))
        self.registry.register(DummyAction("get_now_playing"))
        self.registry.register(DummyAction("like_music"))
        self.registry.register(DummyAction("set_music_mode"))
        self.registry.register(DummyAction("play_music"))
        self.registry.register(DummyAction("open_whatsapp_chat"))
        self.registry.register(DummyAction("end_whatsapp_call"))
        self.registry.register(DummyAction("initiate_whatsapp_call", risk=RiskLevel.HIGH, requires_confirm=True))
        self.registry.register(DummyAction("get_system_status"))
        self.registry.register(DummyAction("create_reminder"))
        self.registry.register(DummyAction("list_reminders"))
        self.registry.register(DummyAction("get_weather"))
        self.registry.register(DummyAction("sync_contacts"))
        self.registry.register(DummyAction("speak_text"))
        self.registry.register(DummyAction("send_whatsapp_message"))
        self.router = FastIntentRouter(self.registry)

    def test_music_controls_matching(self) -> None:
        # Pause
        m = self.router.match("pause")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "control_music")
        self.assertEqual(m.params.get("command"), "pause")

        m = self.router.match("stop the music")
        self.assertIsNotNone(m)
        self.assertEqual(m.params.get("command"), "pause")

        # Resume
        m = self.router.match("resume")
        self.assertIsNotNone(m)
        self.assertEqual(m.params.get("command"), "resume")

        m = self.router.match("unpause")
        self.assertIsNotNone(m)
        self.assertEqual(m.params.get("command"), "resume")

        # Skip / Next
        m = self.router.match("next song")
        self.assertIsNotNone(m)
        self.assertEqual(m.params.get("command"), "next")

        m = self.router.match("skip")
        self.assertIsNotNone(m)
        self.assertEqual(m.params.get("command"), "next")

        # Previous
        m = self.router.match("previous track")
        self.assertIsNotNone(m)
        self.assertEqual(m.params.get("command"), "previous")

    def test_now_playing_matching(self) -> None:
        for phrase in ["what's playing", "what song is this", "now playing", "current song"]:
            m = self.router.match(phrase)
            self.assertIsNotNone(m, f"Failed on phrase: {phrase}")
            self.assertEqual(m.action_name, "get_now_playing")

    def test_music_modes_and_volume(self) -> None:
        m = self.router.match("shuffle on")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "set_music_mode")
        self.assertTrue(m.params["state"])

        m = self.router.match("repeat off")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "set_music_mode")
        self.assertFalse(m.params["state"])

        m = self.router.match("mute")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "control_music")
        self.assertEqual(m.params["volume"], 0)

    def test_play_track_and_playlist(self) -> None:
        m = self.router.match("play Starboy")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "play_music")
        self.assertEqual(m.params["query"], "starboy")
        self.assertEqual(m.params["category"], "track")

        m = self.router.match("play playlist Chill Vibes")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "play_music")
        self.assertEqual(m.params["query"], "chill vibes")
        self.assertEqual(m.params["category"], "playlist")

        m = self.router.match("play artist Queen")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "play_music")
        self.assertEqual(m.params["query"], "queen")
        self.assertEqual(m.params["category"], "artist")

    def test_conversational_questions_not_matched(self) -> None:
        # Conversational questions should never match fast play/control intents
        self.assertIsNone(self.router.match("how to play guitar?"))
        self.assertIsNone(self.router.match("why did you pause?"))
        self.assertIsNone(self.router.match("what is the weather today?"))
        self.assertIsNone(self.router.match("can you explain quantum mechanics?"))
        self.assertIsNone(self.router.match("tell me a joke"))

    def test_whatsapp_and_status(self) -> None:
        m = self.router.match("call Rahul")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "initiate_whatsapp_call")
        self.assertEqual(m.params["contact_name"], "rahul")

        m = self.router.match("open whatsapp")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "open_whatsapp_chat")

        m = self.router.match("hang up")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "end_whatsapp_call")

        m = self.router.match("system status")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "get_system_status")

    def test_reminders(self) -> None:
        m = self.router.match("remind me to call Mom")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "create_reminder")
        self.assertEqual(m.params["title"], "call Mom")

        m = self.router.match("show my reminders")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "list_reminders")

    def test_sync_contacts(self) -> None:
        for phrase in ["sync contacts", "sync my contacts", "import contacts", "refresh contacts"]:
            m = self.router.match(phrase)
            self.assertIsNotNone(m, f"Failed on phrase: {phrase}")
            self.assertEqual(m.action_name, "sync_contacts")

    def test_wake_word_prefix_stripping(self) -> None:
        # User speaking naturally with "Hey Prixy" or "Prixy,"
        m1 = self.router.match("Hey Prixy, call Ravi")
        self.assertIsNotNone(m1)
        self.assertEqual(m1.action_name, "initiate_whatsapp_call")
        self.assertEqual(m1.params["contact_name"], "ravi")

        m2 = self.router.match("Prixy, pause")
        self.assertIsNotNone(m2)
        self.assertEqual(m2.action_name, "control_music")
        self.assertEqual(m2.params["command"], "pause")

        m3 = self.router.match("Hey Prixy.")
        self.assertIsNotNone(m3)
        self.assertEqual(m3.action_name, "speak_text")
        self.assertEqual(m3.params["text"], "I'm listening.")

    def test_send_whatsapp_message_fast_match(self) -> None:
        m = self.router.match("send a WhatsApp message to Ravi saying I'll be there soon")
        self.assertIsNotNone(m)
        self.assertEqual(m.action_name, "send_whatsapp_message")
        self.assertEqual(m.params["contact_name"], "ravi")
        self.assertEqual(m.params["message"], "i'll be there soon")

    def test_unregistered_action_falls_back_to_none(self) -> None:
        # If play_music is unregistered, matching should return None
        self.registry.unregister("play_music")
        self.assertIsNone(self.router.match("play Starboy"))

    async def test_execute_fast_intent(self) -> None:
        m = self.router.match("pause")
        self.assertIsNotNone(m)
        res = await self.router.execute_fast_intent(m, ActionContext())
        self.assertTrue(res.success)
        self.assertEqual(res.message, "Music paused.")
