"""Action tools for safe, confirmation-enforced WhatsApp calling."""

from __future__ import annotations

from typing import Any, Optional

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.integrations.whatsapp.base import Contact, WhatsAppAdapter
from prixy.integrations.whatsapp.macos_whatsapp import MacOSWhatsAppAdapter


class InitiateWhatsAppCallAction(BaseAction):
    """Initiate a WhatsApp voice call with mandatory contact resolution and user confirmation."""

    name = "initiate_whatsapp_call"
    description = (
        "Initiate a voice call on WhatsApp to an approved contact. "
        "Strictly requires explicit user confirmation before any call is placed."
    )
    risk_level = RiskLevel.HIGH
    requires_confirmation = True

    def __init__(
        self, adapter: Optional[WhatsAppAdapter] = None, enforce_confirmation: Optional[bool] = None
    ) -> None:
        self.adapter = adapter or MacOSWhatsAppAdapter()
        self.enforce_confirmation = enforce_confirmation

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "contact_name": {
                    "type": "string",
                    "description": "Name or identifier of the contact to call.",
                }
            },
            "required": ["contact_name"],
        }

    def confirmation_prompt(self, params: dict[str, Any]) -> str:
        return f"Should I call {params['contact_name']} on WhatsApp?"

    async def prepare_confirmation(self, params: dict[str, Any]) -> ActionResult:
        name = params["contact_name"].strip()
        candidates = await self.adapter.resolve_contact(name)
        if not candidates:
            return ActionResult.fail(error=f"No contact found matching '{name}'.")
        if len(candidates) != 1:
            options = ", ".join(contact.display_name() for contact in candidates)
            return ActionResult.fail(error=f"That name is ambiguous. Matches: {options}.")
        target = candidates[0]
        phone = "".join(ch for ch in (target.phone_number or "") if ch.isdigit())
        if not 7 <= len(phone) <= 15:
            return ActionResult.fail(error=f"{target.name} does not have a valid phone number.")
        bound = {"contact_name": target.name, "_bound_phone": phone}
        return ActionResult.needs_confirmation(
            prompt=f"Should I call {target.name} ({target.phone_number}) on WhatsApp?",
            data=bound,
            metadata={"bound_contact": target.name, "bound_phone": phone},
        )

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        contact_name = params["contact_name"].strip()
        if not contact_name:
            return ActionResult.fail(error="Contact name cannot be empty.")

        # 1. Resolve contact
        candidates = await self.adapter.resolve_contact(contact_name)

        if not candidates:
            return ActionResult.fail(
                error=f"No contact found matching '{contact_name}'.",
                message=f"I couldn't find '{contact_name}' in your contacts. Please check the spelling or add them first.",
            )

        # 2. Check for Ambiguity (Multiple contacts match query)
        if len(candidates) > 1:
            names = [c.display_name() for c in candidates]
            ambiguity_msg = (
                f"I found {len(candidates)} contacts matching '{contact_name}': {', '.join(names)}. "
                "Which specific person would you like to call?"
            )
            return ActionResult.fail(error="Ambiguous contact query.", message=ambiguity_msg)

        target_contact: Contact = candidates[0]
        bound_phone = params.get("_bound_phone")
        actual_phone = "".join(ch for ch in (target_contact.phone_number or "") if ch.isdigit())
        if bound_phone and actual_phone != bound_phone:
            return ActionResult.fail(error="The contact number changed after approval. Please request the call again.")

        # 3. Check for User Confirmation or Granted Permissions
        needs_conf = self.enforce_confirmation if self.enforce_confirmation is not None else True
        if not context.confirmed_by_user and needs_conf:
            prompt = f"I found {target_contact.name}. Should I call them on WhatsApp?"
            return ActionResult.needs_confirmation(
                prompt=prompt,
                data={
                    "contact_name": target_contact.name,
                    "phone_number": target_contact.phone_number,
                },
                metadata={"bound_contact": target_contact.name},
            )

        # 4. Verified User Approved: Initiate Call
        success = await self.adapter.initiate_call(target_contact)
        if success:
            return ActionResult.ok(
                data={
                    "contact": target_contact.name,
                    "phone": target_contact.phone_number,
                    "status": "initiated",
                },
                message=f"Initiating your WhatsApp call to {target_contact.name}.",
            )
        else:
            return ActionResult.fail(
                error="Failed to automate WhatsApp call.",
                message="I was unable to initiate the call in WhatsApp. Please check that WhatsApp is running.",
            )


class EndWhatsAppCallAction(BaseAction):
    """Terminate an active WhatsApp voice call."""

    name = "end_whatsapp_call"
    description = "End or hang up an active WhatsApp voice call."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(
        self, adapter: Optional[WhatsAppAdapter] = None, enforce_confirmation: Optional[bool] = None
    ) -> None:
        self.adapter = adapter or MacOSWhatsAppAdapter()
        self.enforce_confirmation = enforce_confirmation

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {},
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        if await self.adapter.end_call():
            return ActionResult.ok(message="Ended WhatsApp call.")
        return ActionResult.fail(error="Could not verify that the WhatsApp call ended.")


class SearchContactsAction(BaseAction):
    """Look up contacts safely without initiating calls."""

    name = "search_contacts"
    description = "Search the user contact book for contact details."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(
        self, adapter: Optional[WhatsAppAdapter] = None, enforce_confirmation: Optional[bool] = None
    ) -> None:
        self.adapter = adapter or MacOSWhatsAppAdapter()
        self.enforce_confirmation = enforce_confirmation

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Contact name or phone query.",
                }
            },
            "required": ["query"],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        query = params["query"]
        contacts = await self.adapter.resolve_contact(query)
        if not contacts:
            return ActionResult.ok(data=[], message=f"No contacts found matching '{query}'.")

        res_data = [{"name": c.name, "phone": c.phone_number, "label": c.label} for c in contacts]
        return ActionResult.ok(
            data=res_data,
            message=f"Found {len(contacts)} contact(s): {', '.join([c.display_name() for c in contacts])}.",
        )


class SendWhatsAppMessageAction(BaseAction):
    """Send a WhatsApp text message to an approved contact."""

    name = "send_whatsapp_message"
    description = (
        "Send a text message to a contact on WhatsApp. "
        "Requires recipient contact name and the message text."
    )
    risk_level = RiskLevel.MEDIUM
    requires_confirmation = True

    def __init__(
        self, adapter: Optional[WhatsAppAdapter] = None, enforce_confirmation: Optional[bool] = None
    ) -> None:
        self.adapter = adapter or MacOSWhatsAppAdapter()
        self.enforce_confirmation = enforce_confirmation

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "contact_name": {
                    "type": "string",
                    "description": "Name of the contact to send the WhatsApp message to.",
                },
                "message": {
                    "type": "string",
                    "description": "The exact text message content to send.",
                },
            },
            "required": ["contact_name", "message"],
        }

    def confirmation_prompt(self, params: dict[str, Any]) -> str:
        return f"Should I send this WhatsApp message to {params['contact_name']}: {params['message']}?"

    async def prepare_confirmation(self, params: dict[str, Any]) -> ActionResult:
        name = params["contact_name"].strip()
        message = params["message"].strip()
        if not message:
            return ActionResult.fail(error="WhatsApp message cannot be empty.")
        candidates = await self.adapter.resolve_contact(name)
        if not candidates:
            return ActionResult.fail(error=f"No contact found matching '{name}'.")
        if len(candidates) != 1:
            options = ", ".join(contact.display_name() for contact in candidates)
            return ActionResult.fail(error=f"That name is ambiguous. Matches: {options}.")
        target = candidates[0]
        phone = "".join(ch for ch in (target.phone_number or "") if ch.isdigit())
        if not 7 <= len(phone) <= 15:
            return ActionResult.fail(error=f"{target.name} does not have a valid phone number.")
        bound = {"contact_name": target.name, "message": message, "_bound_phone": phone}
        return ActionResult.needs_confirmation(
            prompt=f"Should I send this WhatsApp message to {target.name} ({target.phone_number}): {message}?",
            data=bound,
            metadata={"bound_contact": target.name, "bound_phone": phone},
        )

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        contact_name = params["contact_name"].strip()
        message = params["message"].strip()
        if not contact_name or not message:
            return ActionResult.fail(error="A contact name and non-empty message are required.")

        # 1. Resolve recipient
        candidates = await self.adapter.resolve_contact(contact_name)
        if not candidates:
            return ActionResult.fail(
                error=f"No contact found matching '{contact_name}'.",
                message=f"I couldn't find '{contact_name}' in your contacts to message.",
            )

        if len(candidates) > 1:
            names = [c.display_name() for c in candidates]
            return ActionResult.fail(
                error="Ambiguous contact query.",
                message=f"I found {len(candidates)} contacts matching '{contact_name}': {', '.join(names)}. Which one should I message?",
            )

        target = candidates[0]
        bound_phone = params.get("_bound_phone")
        actual_phone = "".join(ch for ch in (target.phone_number or "") if ch.isdigit())
        if bound_phone and actual_phone != bound_phone:
            return ActionResult.fail(error="The contact number changed after approval. Please review and send again.")

        # 2. Check for User Confirmation or Granted Permissions
        needs_conf = self.enforce_confirmation if self.enforce_confirmation is not None else True
        if not context.confirmed_by_user and needs_conf:
            return ActionResult.needs_confirmation(
                prompt=f"Should I send this message to {target.name} on WhatsApp: \"{message}\"?",
                data={"contact_name": target.name, "message": message, "phone": target.phone_number},
                metadata={"bound_contact": target.name},
            )

        # 3. Verified approved: dispatch message and verify send in chat
        success = await self.adapter.send_message(target, message)
        if success:
            return ActionResult.ok(
                data={"contact": target.name, "message": message, "verified": True},
                message=f"Sent WhatsApp message to {target.name}: \"{message}\"",
            )
        return ActionResult.fail(
            error="Failed to verify WhatsApp message send in chat.",
            message=f"I couldn't verify that the message was sent to {target.name} in WhatsApp. Please check your WhatsApp chat.",
        )


class OpenWhatsAppChatAction(BaseAction):
    """Open WhatsApp conversation with a contact or launch WhatsApp."""

    name = "open_whatsapp_chat"
    description = "Open the WhatsApp chat conversation with a specific contact, or launch the WhatsApp app."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(
        self, adapter: Optional[WhatsAppAdapter] = None, enforce_confirmation: Optional[bool] = None
    ) -> None:
        self.adapter = adapter or MacOSWhatsAppAdapter()
        self.enforce_confirmation = enforce_confirmation

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "contact_name": {
                    "type": "string",
                    "description": "Optional name of the contact whose chat to open.",
                }
            },
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        import asyncio
        contact_name = params.get("contact_name", "").strip()

        if not contact_name:
            if getattr(self.adapter, "mock_mode", False):
                return ActionResult.ok(message="Opened WhatsApp.")
            try:
                proc = await asyncio.create_subprocess_exec("open", "-a", "WhatsApp")
                await proc.wait()
                if proc.returncode != 0:
                    return ActionResult.fail(error="Could not open WhatsApp.")
                return ActionResult.ok(message="Opened WhatsApp.")
            except Exception as e:
                return ActionResult.fail(error=f"Could not open WhatsApp: {e}")

        candidates = await self.adapter.resolve_contact(contact_name)
        if not candidates:
            return ActionResult.fail(
                error=f"Contact '{contact_name}' not found.",
                message=f"I couldn't find '{contact_name}' in your contacts.",
            )

        target = candidates[0]
        success = await self.adapter.open_chat(target)
        if success:
            return ActionResult.ok(
                data={"contact": target.name},
                message=f"Opened WhatsApp chat with {target.name}.",
            )
        return ActionResult.fail(error="Failed to open WhatsApp chat.")


class SyncContactsAction(BaseAction):
    """Sync contacts from macOS Contacts app into Prixy for WhatsApp calling and messaging."""

    name = "sync_contacts"
    description = (
        "Sync contacts from Apple macOS Contacts app into Prixy's address book for WhatsApp calling and messaging. "
        "Allows Prixy to recognize all your phone contacts by name."
    )
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(self, contact_book: Optional[Any] = None) -> None:
        from prixy.integrations.whatsapp.contacts import ContactBookManager
        self.contact_book = contact_book or ContactBookManager()

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {},
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        import asyncio
        loop = asyncio.get_running_loop()
        added, total, message = await loop.run_in_executor(None, self.contact_book.sync_macos_contacts)
        if added > 0 or "already up to date" in message.lower() or "successfully" in message.lower():
            return ActionResult.ok(
                data={"added": added, "total": total},
                message=message,
            )
        return ActionResult.fail(error=message, message=message)


