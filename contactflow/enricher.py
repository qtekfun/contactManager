"""Optional LinkedIn CSV enrichment."""

from __future__ import annotations

from pathlib import Path
import unicodedata

import pandas as pd
from rapidfuzz import fuzz

from contactflow.models import Contact, ContactField


def _to_name_key(value: str) -> str:
	lowered = value.strip().lower()
	nfd = unicodedata.normalize("NFD", lowered)
	ascii_only = nfd.encode("ascii", errors="ignore").decode("ascii")
	return " ".join(ascii_only.split())


def _best_name_match(contacts: list[Contact], linkedin_name_key: str) -> tuple[Contact | None, float]:
	best_contact: Contact | None = None
	best_score = 0.0

	for contact in contacts:
		contact_key = getattr(contact, "_name_key", "") or _to_name_key(contact.get_name())
		if not contact_key or not linkedin_name_key:
			continue
		score = fuzz.token_sort_ratio(contact_key, linkedin_name_key) / 100.0
		if score > best_score:
			best_score = score
			best_contact = contact

	return best_contact, best_score


def enrich_from_linkedin(contacts: list[Contact], csv_path: Path) -> list[Contact]:
	"""Enrich contacts from LinkedIn Connections.csv export.

	No-op when csv_path is empty or missing.
	"""
	if not csv_path or not str(csv_path).strip() or not csv_path.exists():
		return contacts

	try:
		df = pd.read_csv(csv_path)
	except Exception:
		return contacts

	required_cols = {
		"First Name",
		"Last Name",
		"Email Address",
		"Company",
		"Position",
	}
	if not required_cols.issubset(set(df.columns)):
		return contacts

	enriched_count = 0

	for _, row in df.iterrows():
		first = str(row.get("First Name", "") or "").strip()
		last = str(row.get("Last Name", "") or "").strip()
		email = str(row.get("Email Address", "") or "").strip().lower()
		company = str(row.get("Company", "") or "").strip()
		position = str(row.get("Position", "") or "").strip()

		linkedin_name = " ".join([part for part in [first, last] if part]).strip()
		linkedin_name_key = _to_name_key(linkedin_name)
		if not linkedin_name_key:
			continue

		matched, score = _best_name_match(contacts, linkedin_name_key)
		if not matched or score < 0.85:
			continue

		changed = False

		if email:
			existing_emails = {field.value.strip().lower() for field in matched.emails}
			if email not in existing_emails:
				matched.emails.append(ContactField(value=email, source="linkedin"))
				changed = True

		org_value = " – ".join([part for part in [company, position] if part]).strip()
		has_org = any(field.value.strip() for field in matched.org)
		if org_value and not has_org:
			matched.org.append(ContactField(value=org_value, source="linkedin"))
			changed = True

		if changed:
			enriched_count += 1

	print(f"Enriched {enriched_count} contact(s) from LinkedIn")
	return contacts
