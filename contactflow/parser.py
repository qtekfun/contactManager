"""vCard parser and multi-file loader."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import vobject

from contactflow.models import Contact, ContactField


def _extract_text(component, attr: str) -> str:
    """Return the string value of a vCard component attribute, or ''."""
    try:
        obj = getattr(component, attr, None)
        if obj is None:
            return ""
        value = obj.value
        return str(value).strip() if value else ""
    except Exception:
        return ""


def _extract_all(component, attr: str) -> list[str]:
    """Return all values for a repeatable vCard attribute (e.g. TEL, EMAIL)."""
    try:
        contents = component.contents.get(attr.lower(), [])
        result = []
        for item in contents:
            val = item.value
            if val:
                result.append(str(val).strip())
        return [v for v in result if v]
    except Exception:
        return []


def _parse_vcard(vcard: vobject.vCard, source: str) -> Contact:
    """Convert a single vobject vCard into a Contact."""
    full_name_val = _extract_text(vcard, "fn")
    phones_vals = _extract_all(vcard, "tel")
    emails_vals = _extract_all(vcard, "email")
    org_val = _extract_text(vcard, "org")
    note_val = _extract_text(vcard, "note")

    # PHOTO — only capture URI-type photos
    photo_url_val: str = ""
    try:
        photo = getattr(vcard, "photo", None)
        if photo is not None:
            params = {k.lower(): v for k, v in photo.params.items()}
            if params.get("value", [""])[0].upper() == "URI":
                photo_url_val = str(photo.value).strip()
    except Exception:
        pass

    # ORG value may be a list (family;given structure in vobject)
    if isinstance(org_val, list):
        org_val = " ".join(str(p) for p in org_val if p).strip()

    def field(value: str) -> ContactField:
        return ContactField(value=value, source=source)

    return Contact(
        id=str(uuid4()),
        full_name=[field(full_name_val)] if full_name_val else [],
        phones=[field(v) for v in phones_vals],
        emails=[field(v) for v in emails_vals],
        org=[field(org_val)] if org_val else [],
        note=[field(note_val)] if note_val else [],
        photo_url=[field(photo_url_val)] if photo_url_val else [],
    )


def load_vcf_files(paths: list[Path]) -> list[Contact]:
    """Parse one or more .vcf files and return a deduplicated list of Contacts.

    Contacts that share the same vCard UID (case-insensitive) across files are
    treated as the same contact — only the first occurrence is kept.
    """
    seen_uids: set[str] = set()
    contacts: list[Contact] = []

    for path in paths:
        source = path.name
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        try:
            vcards = list(vobject.readComponents(text))
        except Exception:
            continue

        for vcard in vcards:
            # Dedup by UID if present
            uid_val: str | None = None
            try:
                uid_val = _extract_text(vcard, "uid") or None
            except Exception:
                pass

            if uid_val:
                key = uid_val.lower()
                if key in seen_uids:
                    continue
                seen_uids.add(key)

            contact = _parse_vcard(vcard, source)
            contacts.append(contact)

    return contacts

