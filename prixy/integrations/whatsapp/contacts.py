"""Contact storage and ambiguity resolution for WhatsApp calling."""

from __future__ import annotations

import difflib
import json
import os
import platform
import subprocess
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

    def sync_macos_contacts(self) -> tuple[int, int, str]:
        """Import or update contacts from Apple macOS Contacts.app (AddressBook).

        Returns:
            (added_count, total_count, message_status)
        """
        if platform.system() != "Darwin":
            return (0, len(self._contacts), "macOS Contacts sync is only supported on Apple macOS.")

        binary_path = Path(__file__).resolve().parent / "native" / "sync_contacts"
        swift_src = Path(__file__).resolve().parent / "native" / "sync_contacts.swift"

        # Auto-compile helper binary if missing
        if not binary_path.exists() and swift_src.exists():
            try:
                os.makedirs("/tmp/clang-cache", exist_ok=True)
                proc = subprocess.run(
                    [
                        "swiftc",
                        "-module-cache-path",
                        "/tmp/clang-cache",
                        "-O",
                        str(swift_src),
                        "-o",
                        str(binary_path),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=12.0,
                    check=False,
                )
                if proc.returncode == 0 and binary_path.exists():
                    os.chmod(binary_path, 0o755)
                    logger.info("Successfully compiled sync_contacts Swift helper.")
                elif proc.returncode != 0:
                    logger.warning(
                        f"Could not compile sync_contacts Swift helper: {proc.stderr.strip() or 'Unknown compiler error'}"
                    )
            except subprocess.TimeoutExpired:
                logger.warning("Swift compilation of sync_contacts helper timed out after 12s.")
            except Exception as e:
                logger.warning(f"Could not compile sync_contacts Swift helper: {e}")

        if not binary_path.exists() or not os.access(binary_path, os.X_OK):
            return (0, len(self._contacts), "Could not find or compile the native macOS Contacts sync helper.")

        try:
            res = subprocess.run(
                [str(binary_path)],
                capture_output=True,
                text=True,
                timeout=35.0,
            )
        except subprocess.TimeoutExpired:
            return (0, len(self._contacts), "Contacts sync timed out waiting for user permission or response.")
        except Exception as e:
            return (0, len(self._contacts), f"Error running contacts sync tool: {e}")

        if res.returncode != 0:
            err = res.stderr.strip()
            if "DENIED" in err or "not granted" in err.lower():
                return (
                    0,
                    len(self._contacts),
                    "macOS Contacts access was not granted. Please enable Contacts permission in System Settings → Privacy & Security → Contacts.",
                )
            return (0, len(self._contacts), f"Failed to sync contacts from macOS: {err or 'Unknown error'}")

        raw_output = res.stdout.strip()
        if not raw_output:
            return (0, len(self._contacts), "No contacts found in macOS Contacts.")

        try:
            imported = json.loads(raw_output)
            if not isinstance(imported, list):
                return (0, len(self._contacts), "Malformed data received from Contacts helper.")
        except json.JSONDecodeError as jde:
            logger.error(f"Failed to parse contacts JSON: {jde}")
            return (0, len(self._contacts), "Could not parse contact records from macOS Contacts.")

        # Merge with existing contacts (avoid duplicates by name & phone)
        existing_lookup = {
            (c.name.lower().strip(), (c.phone_number or "").strip()): c
            for c in self._contacts
        }
        added_count = 0

        for item in imported:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            name = item["name"].strip()
            phone = item.get("phone_number", "").strip()
            label = item.get("label", "Mobile").strip()

            key = (name.lower(), phone)
            if key not in existing_lookup:
                new_contact = Contact(
                    name=name,
                    phone_number=phone if phone else None,
                    label=label,
                )
                self._contacts.append(new_contact)
                existing_lookup[key] = new_contact
                added_count += 1

        if added_count > 0:
            self._save()
            msg = f"Successfully synced {added_count} new contacts from macOS Contacts ({len(self._contacts)} total)."
            logger.info(msg)
            return (added_count, len(self._contacts), msg)

        return (0, len(self._contacts), f"All {len(self._contacts)} contacts are already up to date with macOS Contacts.")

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

