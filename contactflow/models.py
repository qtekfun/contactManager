"""Pydantic v2 data models for ContactFlow."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class ContactField(BaseModel):
    """A single field value with attribution to its source file."""

    model_config = ConfigDict(frozen=False)

    value: str
    source: str  # filename the field came from


class Contact(BaseModel):
    """A single contact aggregated from one or more vCard entries."""

    model_config = ConfigDict(frozen=False)

    id: str = Field(default_factory=lambda: str(uuid4()))
    full_name: list[ContactField] = Field(default_factory=list)
    phones: list[ContactField] = Field(default_factory=list)
    emails: list[ContactField] = Field(default_factory=list)
    org: list[ContactField] = Field(default_factory=list)
    note: list[ContactField] = Field(default_factory=list)
    photo_url: list[ContactField] = Field(default_factory=list)

    # Private normalisation key set by normaliser.py; not serialised.
    _name_key: str = ""

    def get_name(self) -> str:
        """Return the first full_name value, or an empty string."""
        return self.full_name[0].value if self.full_name else ""


class DuplicatePair(BaseModel):
    """A scored pair of potentially duplicate contacts."""

    model_config = ConfigDict(frozen=False)

    contact_a: Contact
    contact_b: Contact
    score: float
    auto_merged: bool = False


class MergeLogEntry(BaseModel):
    """An immutable record of a single merge operation."""

    model_config = ConfigDict(frozen=False)

    timestamp: datetime = Field(default_factory=datetime.utcnow)
    contact_a_id: str
    contact_b_id: str
    score: float
    result_contact: Contact
    auto: bool
