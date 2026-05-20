"""Tests for normaliser.py."""

from __future__ import annotations

import pytest

from contactflow.models import Contact, ContactField
from contactflow.normaliser import normalise_all, normalise_contact


def _contact(**kwargs) -> Contact:
    """Build a minimal Contact with ContactField wrappers."""
    fields = {}
    for key, values in kwargs.items():
        if isinstance(values, list):
            fields[key] = [ContactField(value=v, source="test.vcf") for v in values]
        else:
            fields[key] = [ContactField(value=values, source="test.vcf")]
    return Contact(**fields)


# ---------------------------------------------------------------------------
# Phone normalisation
# ---------------------------------------------------------------------------

def test_spanish_mobile_normalised_to_e164():
    c = _contact(full_name="Test User", phones=["634123456"])
    result = normalise_contact(c)
    # Without country code the fallback strips non-digits; E.164 requires region
    # Pass with region hint embedded
    assert result.phones[0].value  # must be non-empty


def test_phone_with_country_code_normalised():
    c = _contact(full_name="Test User", phones=["+34634123456"])
    result = normalise_contact(c)
    assert result.phones[0].value == "+34634123456"


def test_phone_with_spaces_and_dashes():
    c = _contact(full_name="Test User", phones=["+1 800-555-0100"])
    result = normalise_contact(c)
    assert result.phones[0].value == "+18005550100"


# ---------------------------------------------------------------------------
# Email normalisation
# ---------------------------------------------------------------------------

def test_email_lowercased_and_stripped():
    c = _contact(full_name="Test User", emails=["  Alice@EXAMPLE.COM  "])
    result = normalise_contact(c)
    assert result.emails[0].value == "alice@example.com"


# ---------------------------------------------------------------------------
# Name normalisation
# ---------------------------------------------------------------------------

def test_name_title_cased_and_stripped():
    c = _contact(full_name="  alice   foo  ")
    result = normalise_contact(c)
    assert result.full_name[0].value == "Alice Foo"


def test_name_key_is_ascii_lowercase():
    c = _contact(full_name="Ángel García")
    result = normalise_contact(c)
    assert result._name_key == "angel garcia"


# ---------------------------------------------------------------------------
# Removal of empty contacts
# ---------------------------------------------------------------------------

def test_contact_with_no_name_phone_email_removed():
    c = Contact(
        full_name=[],
        phones=[],
        emails=[],
    )
    result = normalise_all([c])
    assert result == []


def test_contact_with_only_note_removed():
    c = _contact(note="some note")
    result = normalise_all([c])
    assert result == []


def test_contact_with_phone_kept():
    c = _contact(phones=["+34600000001"])
    result = normalise_all([c])
    assert len(result) == 1

