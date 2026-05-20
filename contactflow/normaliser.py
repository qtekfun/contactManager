"""Field normalisation: phone (E.164), email (lowercase), name (title-case + key)."""

from __future__ import annotations

import re
import unicodedata
from copy import deepcopy

import phonenumbers

from contactflow.models import Contact, ContactField

# Matches any character that is not a digit or a leading +
_NON_DIGIT_RE = re.compile(r"(?<!^)[^\d]|(?<=.)\+")
_NON_PRINTABLE_RE = re.compile(r"[^\x20-\x7E\u00A0-\uFFFF]")


# ---------------------------------------------------------------------------
# Phone normalisation
# ---------------------------------------------------------------------------

def _normalise_phone(value: str) -> str:
    """Parse to E.164; on failure strip everything except digits and leading +."""
    for region in (None, "US"):
        try:
            parsed = phonenumbers.parse(value, region)
            if phonenumbers.is_valid_number(parsed):
                return phonenumbers.format_number(
                    parsed, phonenumbers.PhoneNumberFormat.E164
                )
        except phonenumbers.NumberParseException:
            pass

    # Fallback: keep leading + then digits only
    stripped = value.strip()
    if stripped.startswith("+"):
        return "+" + re.sub(r"\D", "", stripped[1:])
    return re.sub(r"\D", "", stripped)


# ---------------------------------------------------------------------------
# Email normalisation
# ---------------------------------------------------------------------------

def _normalise_email(value: str) -> str:
    return value.strip().lower()


# ---------------------------------------------------------------------------
# Name normalisation
# ---------------------------------------------------------------------------

def _normalise_name(value: str) -> str:
    """Strip extra whitespace, remove non-printable chars, apply title-case."""
    cleaned = _NON_PRINTABLE_RE.sub("", value)
    cleaned = " ".join(cleaned.split())  # collapse internal whitespace
    return cleaned.title()


def _name_key(value: str) -> str:
    """Lowercase, NFD-decomposed, ASCII-only key for scoring."""
    nfd = unicodedata.normalize("NFD", value.lower())
    ascii_only = nfd.encode("ascii", errors="ignore").decode("ascii")
    return " ".join(ascii_only.split())


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def normalise_contact(contact: Contact) -> Contact:
    """Return a new Contact with all fields normalised (original is not mutated)."""
    c = deepcopy(contact)

    # Names
    c.full_name = [
        ContactField(value=_normalise_name(f.value), source=f.source)
        for f in c.full_name
        if f.value.strip()
    ]
    # Store the name key on the private attribute
    name_val = c.full_name[0].value if c.full_name else ""
    c._name_key = _name_key(name_val)

    # Phones
    c.phones = [
        ContactField(value=_normalise_phone(f.value), source=f.source)
        for f in c.phones
        if f.value.strip()
    ]

    # Emails
    c.emails = [
        ContactField(value=_normalise_email(f.value), source=f.source)
        for f in c.emails
        if f.value.strip()
    ]

    return c


def normalise_all(contacts: list[Contact]) -> list[Contact]:
    """Normalise every contact and drop entries with no name, phone, or email."""
    result = []
    for contact in contacts:
        c = normalise_contact(contact)
        if not c.full_name and not c.phones and not c.emails:
            continue
        result.append(c)
    return result

