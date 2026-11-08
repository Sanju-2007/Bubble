"""Abstract specifications and data models for WhatsApp integration."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class CallStatus(str, Enum):
    """Lifecycle status of a WhatsApp voice call."""

    IDLE = "idle"
    CONFIRMATION_PENDING = "confirmation_pending"
    INITIATING = "initiating"
    IN_CALL = "in_call"
    ENDED = "ended"
    FAILED = "failed"


@dataclass
class Contact:
    """Represents an authorized user contact."""

    name: str
    phone_number: Optional[str] = None
    contact_id: Optional[str] = None
    label: str = "Mobile"

    def display_name(self) -> str:
        if self.phone_number:
            return f"{self.name} ({self.phone_number})"
        return self.name


class WhatsAppAdapter(ABC):
    """Abstract interface for WhatsApp calling and contact resolution."""

    @abstractmethod
    async def is_app_installed(self) -> bool:
        """Check whether WhatsApp Desktop is installed on the operating system."""
        pass

    @abstractmethod
    async def resolve_contact(self, query: str) -> list[Contact]:
        """Resolve a spoken name to one or more matched contacts."""
        pass

    @abstractmethod
    async def initiate_call(self, contact: Contact) -> bool:
        """Initiate an audio call to the specified contact."""
        pass

    @abstractmethod
    async def end_call(self) -> bool:
        """Terminate the active voice call."""
        pass

    @abstractmethod
    async def send_message(self, contact: Contact, message: str) -> bool:
        """Send a WhatsApp text message to the specified contact."""
        pass

    @abstractmethod
    async def open_chat(self, contact: Contact) -> bool:
        """Open WhatsApp chat with the specified contact."""
        pass

