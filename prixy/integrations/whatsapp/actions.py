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

    def __init__(self, adapter: Optional[WhatsAppAdapter] = None) -> None:
        self.adapter = adapter or MacOSWhatsAppAdapter()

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

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        contact_name = params["contact_name"].strip()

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

        # 3. Enforce Mandatory Confirmation
        if not context.confirmed_by_user:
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

    def __init__(self, adapter: Optional[WhatsAppAdapter] = None) -> None:
        self.adapter = adapter or MacOSWhatsAppAdapter()

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {},
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        await self.adapter.end_call()
        return ActionResult.ok(message="Ended WhatsApp call.")


class SearchContactsAction(BaseAction):
    """Look up contacts safely without initiating calls."""

    name = "search_contacts"
    description = "Search the user contact book for contact details."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(self, adapter: Optional[WhatsAppAdapter] = None) -> None:
        self.adapter = adapter or MacOSWhatsAppAdapter()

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

