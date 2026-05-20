"""vCard writer and merge_log.json writer."""

from __future__ import annotations

import json
from pathlib import Path

from contactflow.models import Contact, MergeLogEntry


def _name_parts(full_name: str) -> tuple[str, str]:
	"""Split full name into family/given using the last space as separator."""
	name = full_name.strip()
	if not name:
		return "", ""
	if " " not in name:
		return "", name
	given, family = name.rsplit(" ", 1)
	return family, given


def _vcard_lines(contact: Contact) -> list[str]:
	"""Map a contact to vCard 3.0 lines."""
	full_name = contact.get_name()
	family, given = _name_parts(full_name)

	lines = [
		"BEGIN:VCARD",
		"VERSION:3.0",
		f"UID:{contact.id}",
		f"FN:{full_name}",
		f"N:{family};{given};;;",
	]

	for field in contact.phones:
		if field.value:
			lines.append(f"TEL;TYPE=CELL:{field.value}")

	for field in contact.emails:
		if field.value:
			lines.append(f"EMAIL:{field.value}")

	for field in contact.org:
		if field.value:
			lines.append(f"ORG:{field.value}")

	for field in contact.note:
		if field.value:
			lines.append(f"NOTE:{field.value}")

	for field in contact.photo_url:
		if field.value:
			lines.append(f"PHOTO;VALUE=URI:{field.value}")

	lines.append("END:VCARD")
	return lines


def export_vcf(contacts: list[Contact], output_path: Path) -> None:
	"""Write contacts as a vCard 3.0 file with CRLF line endings."""
	cards: list[str] = []
	for contact in contacts:
		card = "\r\n".join(_vcard_lines(contact))
		cards.append(card)

	payload = "\r\n".join(cards)
	if payload:
		payload += "\r\n"
	output_path.write_text(payload, encoding="utf-8", newline="")


def export_log(entries: list[MergeLogEntry], log_path: Path) -> None:
	"""Write merge entries to merge_log.json as pretty JSON array."""
	serialised = []
	for entry in entries:
		data = entry.model_dump(mode="json")
		timestamp = entry.timestamp.isoformat()
		data["timestamp"] = timestamp
		serialised.append(data)

	log_path.write_text(json.dumps(serialised, indent=2), encoding="utf-8")


def undo_last_merge(log_path: Path) -> MergeLogEntry | None:
	"""Pop and return the last merge log entry, rewriting the log file."""
	if not log_path.exists():
		return None

	try:
		data = json.loads(log_path.read_text(encoding="utf-8"))
	except (json.JSONDecodeError, OSError):
		return None

	if not isinstance(data, list) or not data:
		return None

	popped = data.pop()
	log_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
	return MergeLogEntry.model_validate(popped)
