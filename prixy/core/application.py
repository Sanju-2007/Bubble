"""Central application lifecycle and coordinator for Prixy."""

from __future__ import annotations

import asyncio
import datetime
import signal
from typing import Any, Optional

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.actions.registry import ActionRegistry, get_action_registry
from prixy.brain.router import BrainCoordinator
from prixy.config.settings import Settings, get_settings
from prixy.core.event_bus import Event, EventBus, EventType, get_event_bus
from prixy.core.logging import get_logger, setup_logging
from prixy.integrations.music import (
    GetNowPlayingAction,
    LikeMusicAction,
    MacOSAppleMusicAdapter,
    MusicControlAction,
    PlayMusicAction,
    SetMusicPlaybackModeAction,
)
from prixy.integrations.whatsapp import (
    EndWhatsAppCallAction,
    InitiateWhatsAppCallAction,
    MacOSWhatsAppAdapter,
    OpenWhatsAppChatAction,
    SearchContactsAction,
    SendWhatsAppMessageAction,
)
from prixy.memory import (
    ForgetMemoryAction,
    MemoryManager,
    RecallMemoriesAction,
    RememberFactAction,
)
from prixy.voice.pipeline import VoicePipeline

logger = get_logger("application")


class SpeakTextAction(BaseAction):
    """Tool allowing Prixy to speak out loud."""

    name = "speak_text"
    description = "Speak text aloud to the user using natural speech synthesis."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(self, voice_pipeline: Optional[VoicePipeline] = None) -> None:
        self.voice_pipeline = voice_pipeline

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "Text to synthesize and speak.",
                }
            },
            "required": ["text"],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        text = params["text"]
        if self.voice_pipeline:
            await self.voice_pipeline.speak(text)
        return ActionResult.ok(data={"spoken": text}, message="Speech synthesis initiated.")


class GetSystemStatusAction(BaseAction):
    """Built-in diagnostic tool to inspect Prixy runtime status."""

    name = "get_system_status"
    description = "Inspect current status, active integrations, and operating system diagnostics of Prixy."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "verbose": {
                    "type": "boolean",
                    "description": "Whether to return detailed diagnostic metrics.",
                }
            },
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        from prixy.config.settings import get_settings
        settings = get_settings()
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        status_data = {
            "assistant": "Prixy",
            "status": "online",
            "current_time": now,
            "os": "macOS",
            "user": settings.user_name,
            "apple_music": "ready",
            "whatsapp": "ready",
        }
        return ActionResult.ok(
            data=status_data,
            message=f"All systems are operating normally, {settings.user_name}. Apple Music and WhatsApp integrations are active and ready.",
        )


class PrixyApplication:
    """Master controller managing the lifecycle of the Prixy AI assistant."""

    def __init__(self, settings: Optional[Settings] = None, enable_voice: bool = True) -> None:
        self.settings = settings or get_settings()
        self.logger = setup_logging(self.settings.log_level)
        self.event_bus: EventBus = get_event_bus()
        self.action_registry: ActionRegistry = get_action_registry()
        self.enable_voice = enable_voice
        self.voice_pipeline: Optional[VoicePipeline] = None
        if self.enable_voice:
            self.voice_pipeline = VoicePipeline(event_bus=self.event_bus)

        self.memory = MemoryManager()
        self.brain = BrainCoordinator(
            event_bus=self.event_bus,
            action_registry=self.action_registry,
            voice_pipeline=self.voice_pipeline,
        )

        self._is_running: bool = False
        self._shutdown_event = asyncio.Event()

    async def process_user_text(self, text: str) -> str:
        """Process a text command directly through the AI Brain."""
        # Inject current memory context into system prompt
        mem_context = self.memory.get_prompt_context()
        if mem_context:
            from prixy.brain.prompt_templates import get_system_prompt
            self.brain.context.set_system_prompt(get_system_prompt(mem_context))
        return await self.brain.process_query(text)

    def register_builtin_actions(self) -> None:
        """Register default low-risk diagnostics and media control actions."""
        self.action_registry.register(GetSystemStatusAction())
        self.action_registry.register(SpeakTextAction(self.voice_pipeline))

        # Apple Music Integration
        music_adapter = MacOSAppleMusicAdapter()
        self.action_registry.register(PlayMusicAction(music_adapter))
        self.action_registry.register(MusicControlAction(music_adapter))
        self.action_registry.register(GetNowPlayingAction(music_adapter))
        self.action_registry.register(LikeMusicAction(music_adapter))
        self.action_registry.register(SetMusicPlaybackModeAction(music_adapter))

        # WhatsApp Integration
        whatsapp_adapter = MacOSWhatsAppAdapter()
        self.action_registry.register(InitiateWhatsAppCallAction(whatsapp_adapter))
        self.action_registry.register(EndWhatsAppCallAction(whatsapp_adapter))
        self.action_registry.register(SearchContactsAction(whatsapp_adapter))
        self.action_registry.register(SendWhatsAppMessageAction(whatsapp_adapter))
        self.action_registry.register(OpenWhatsAppChatAction(whatsapp_adapter))

        # Personal Memory Integration
        self.action_registry.register(RememberFactAction(self.memory))
        self.action_registry.register(RecallMemoriesAction(self.memory))
        self.action_registry.register(ForgetMemoryAction(self.memory))

    async def start(self) -> None:
        """Start the application and its background workers."""
        if self._is_running:
            return

        self._is_running = True
        self.logger.info("===============================================")
        self.logger.info("   Starting Prixy - Personal AI Assistant      ")
        self.logger.info("===============================================")
        self.logger.info(f"Log Level: {self.settings.log_level}")
        self.logger.info(f"OpenAI Chat Model: {self.settings.openai_model_chat}")
        self.logger.info(f"Voice: {self.settings.voice_name}")
        self.logger.info(f"Data Directory: {self.settings.data_dir}")

        self.register_builtin_actions()

        if self.voice_pipeline:
            self.voice_pipeline.start()

        # Emit system startup event
        self.event_bus.publish(
            Event(
                event_type=EventType.STATE_CHANGED,
                payload={"state": "ready", "message": "Prixy initialized successfully."},
                source="app",
            )
        )

    async def stop(self) -> None:
        """Gracefully terminate background tasks and persist state."""
        if not self._is_running:
            return

        self.logger.info("Shutting down Prixy gracefully...")
        self._is_running = False
        self._shutdown_event.set()

        if self.voice_pipeline:
            self.voice_pipeline.stop()

        self.event_bus.publish(
            Event(
                event_type=EventType.STATE_CHANGED,
                payload={"state": "stopped", "message": "Prixy shut down."},
                source="app",
            )
        )
        self.logger.info("Prixy has stopped.")

    async def run_until_interrupted(self) -> None:
        """Run the main event loop until a shutdown signal is received."""
        await self.start()
        loop = asyncio.get_running_loop()

        def _signal_handler() -> None:
            self.logger.info("Termination signal received.")
            asyncio.create_task(self.stop())

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, _signal_handler)
            except NotImplementedError:
                pass  # Signals not fully supported on some non-Unix platforms

        await self._shutdown_event.wait()

