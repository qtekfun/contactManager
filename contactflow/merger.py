"""Auto-merge and conflict resolution logic."""

from __future__ import annotations

from collections import deque

from contactflow.models import Contact, ContactField, DuplicatePair, MergeLogEntry
from contactflow.scorer import score_pair


def _canonical(field_name: str, value: str) -> str:
	"""Return the dedup key for a field according to merge rules."""
	if field_name == "emails":
		return value.lower()
	if field_name == "phones":
		return value
	return value


def _merge_field_values(field_name: str, a_values: list[ContactField], b_values: list[ContactField]) -> list[ContactField]:
	"""Merge field values preserving first-seen source attribution."""
	merged: list[ContactField] = []
	seen: set[str] = set()
	for field in [*a_values, *b_values]:
		key = _canonical(field_name, field.value)
		if key in seen:
			continue
		seen.add(key)
		merged.append(ContactField(value=field.value, source=field.source))
	return merged


def merge_contacts(a: Contact, b: Contact) -> Contact:
	"""Return a new merged contact from contacts a and b."""
	a_name = a.get_name()
	b_name = b.get_name()
	chosen_name = a_name if len(a_name) >= len(b_name) else b_name
	chosen_name_source = a.full_name[0].source if len(a_name) >= len(b_name) and a.full_name else (
		b.full_name[0].source if b.full_name else "merged"
	)

	return Contact(
		full_name=[ContactField(value=chosen_name, source=chosen_name_source)] if chosen_name else [],
		phones=_merge_field_values("phones", a.phones, b.phones),
		emails=_merge_field_values("emails", a.emails, b.emails),
		org=_merge_field_values("org", a.org, b.org),
		note=_merge_field_values("note", a.note, b.note),
		photo_url=_merge_field_values("photo_url", a.photo_url, b.photo_url),
	)


def run_auto_merge(
	contacts: list[Contact],
	pairs: list[DuplicatePair],
	threshold: float,
) -> tuple[list[Contact], list[MergeLogEntry]]:
	"""Auto-merge pairs at or above threshold and return updated contacts + log."""
	active: dict[str, Contact] = {c.id: c for c in contacts}
	log_entries: list[MergeLogEntry] = []
	queue = deque(sorted(pairs, key=lambda p: p.score, reverse=True))

	while queue:
		pair = queue.popleft()
		if pair.score < threshold:
			continue

		a_id = pair.contact_a.id
		b_id = pair.contact_b.id
		if a_id not in active or b_id not in active or a_id == b_id:
			continue

		a_contact = active.pop(a_id)
		b_contact = active.pop(b_id)
		merged = merge_contacts(a_contact, b_contact)
		active[merged.id] = merged

		pair.auto_merged = True
		log_entries.append(
			MergeLogEntry(
				contact_a_id=a_id,
				contact_b_id=b_id,
				score=pair.score,
				result_contact=merged,
				auto=True,
			)
		)

		# Re-evaluate the freshly merged record against all active contacts,
		# enabling transitive merges like A+B then (AB)+C.
		for other in list(active.values()):
			if other.id == merged.id:
				continue
			new_score = score_pair(merged, other)
			if new_score >= threshold:
				queue.append(
					DuplicatePair(
						contact_a=merged,
						contact_b=other,
						score=new_score,
						auto_merged=False,
					)
				)

	return list(active.values()), log_entries


def get_review_queue(
	pairs: list[DuplicatePair],
	auto_threshold: float,
	review_threshold: float,
) -> list[DuplicatePair]:
	"""Return pairs in review range [review_threshold, auto_threshold)."""
	return [
		pair
		for pair in pairs
		if review_threshold <= pair.score < auto_threshold
	]
