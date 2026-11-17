"""Contact storage and ambiguity resolution for WhatsApp calling."""

from __future__ import annotations

import difflib
import json
from pathlib import Path
from typing import Optional

from prixy.config.settings import get_settings
from prixy.core.logging import get_logger
from prixy.integrations.whatsapp.base import Contact

logger = get_logger("integrations.whatsapp.contacts")


class ContactBookManager:
    """Manages verified user contacts with strict ambiguity detection."""

    def __init__(self, filepath: Optional[Path] = None) -> None:
        settings = get_settings()
        self.filepath = filepath or (settings.data_dir / "contacts.json")
        self._contacts: list[Contact] = []
        self._load()

    def _load(self) -> None:
        """Load contacts from JSON file or initialize with safe defaults."""
        if self.filepath.exists():
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if not isinstance(data, list):
                        raise ValueError(f"Contacts JSON must be a list, got {type(data).__name__}")
                    self._contacts = [
                        Contact(
                            name=c["name"],
                            phone_number=c.get("phone_number"),
                            contact_id=c.get("contact_id"),
                            label=c.get("label", "Mobile"),
                        )
                        for c in data
                        if isinstance(c, dict) and "name" in c
                    ]
                    logger.info(f"Loaded {len(self._contacts)} contacts from {self.filepath}")
                    return
            except Exception as e:
                logger.error(
                    f"Failed to load contacts file at {self.filepath} ({e}). "
                    "Preserving original file intact to prevent data loss."
                )
                self._contacts = []
                return

        # Initialize an empty contacts file only if none existed
        self._contacts = []
        self._save()

    def _save(self) -> None:
        """Persist contacts to disk."""
        try:
            self.filepath.parent.mkdir(parents=True, exist_ok=True)
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump([c.__dict__ for c in self._contacts], f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save contacts: {e}")

    def add_contact(self, contact: Contact) -> None:
        """Add a new contact to the address book."""
        self._contacts.append(contact)
        self._save()
        logger.info(f"Added contact: {contact.name}")

    def list_contacts(self) -> list[Contact]:
        """Return all contacts."""
        return list(self._contacts)

    def search_contacts(self, query: str) -> list[Contact]:
        """Search contacts with exact matching and fuzzy fallbacks.

        Returns all matching contacts to enable ambiguity detection.
        """
        q = query.lower().strip()
        if not q:
            return []

        # 1. Exact name match (case-insensitive)
        exact_matches = [c for c in self._contacts if c.name.lower() == q]
        if exact_matches:
            return exact_matches

        # 2. Substring match (e.g. "Rahul" matching "Rahul Sharma" and "Rahul Verma")
        substring_matches = [c for c in self._contacts if q in c.name.lower()]
        if substring_matches:
            return substring_matches

        # 3. Fuzzy ratio match for slight pronunciation/spelling differences
        names = [c.name for c in self._contacts]
        close_names = difflib.get_close_matches(query, names, n=3, cutoff=0.6)
        if close_names:
            return [c for c in self._contacts if c.name in close_names]

        return []

