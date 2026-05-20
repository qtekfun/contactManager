"""Tests for merger.py."""

from __future__ import annotations

from datetime import datetime

from contactflow.exporter import export_log, undo_last_merge
from contactflow.merger import get_review_queue, merge_contacts, run_auto_merge
from contactflow.models import Contact, ContactField, DuplicatePair, MergeLogEntry


def _contact(name: str = "", phones: list[str] | None = None, emails: list[str] | None = None) -> Contact:
	phones = phones or []
	emails = emails or []
	return Contact(
		full_name=[ContactField(value=name, source="test.vcf")] if name else [],
		phones=[ContactField(value=v, source="test.vcf") for v in phones],
		emails=[ContactField(value=v, source="test.vcf") for v in emails],
	)


def test_merge_contact_keeps_unique_phones_and_emails():
	a = _contact("Alice Example", ["+34600000001", "+34600000002"], ["Alice@Example.com"])
	b = _contact("Alice Example", ["+34600000002", "+34600000003"], ["alice@example.com", "a2@example.com"])

	merged = merge_contacts(a, b)

	phone_values = [p.value for p in merged.phones]
	email_values = [e.value.lower() for e in merged.emails]

	assert sorted(phone_values) == sorted(["+34600000001", "+34600000002", "+34600000003"])
	assert sorted(email_values) == sorted(["alice@example.com", "a2@example.com"])


def test_run_auto_merge_transitive_chain():
	a = _contact("Person A", ["+34600000001"], ["same@example.com"])
	b = _contact("Person B", ["+34600000001"], ["same@example.com"])
	c = _contact("Person C", ["+34600000001"], ["same@example.com"])

	pairs = [
		DuplicatePair(contact_a=a, contact_b=b, score=1.0, auto_merged=False),
		DuplicatePair(contact_a=b, contact_b=c, score=1.0, auto_merged=False),
	]

	merged_contacts, logs = run_auto_merge([a, b, c], pairs, threshold=0.90)

	assert len(merged_contacts) == 1
	assert len(logs) == 2
	assert all(entry.auto for entry in logs)


def test_get_review_queue_filters_only_review_band():
	a = _contact("A")
	b = _contact("B")

	pairs = [
		DuplicatePair(contact_a=a, contact_b=b, score=0.95, auto_merged=False),
		DuplicatePair(contact_a=a, contact_b=b, score=0.80, auto_merged=False),
		DuplicatePair(contact_a=a, contact_b=b, score=0.64, auto_merged=False),
	]

	queue = get_review_queue(pairs, auto_threshold=0.90, review_threshold=0.65)
	assert [p.score for p in queue] == [0.80]


def test_undo_last_merge_removes_last_log_entry_and_returns_it(tmp_path):
	result_contact = _contact("Merged Person", ["+34600000001"], ["merged@example.com"])
	entries = [
		MergeLogEntry(
			timestamp=datetime(2026, 1, 1, 12, 0, 0),
			contact_a_id="a-1",
			contact_b_id="b-1",
			score=0.91,
			result_contact=result_contact,
			auto=True,
		),
		MergeLogEntry(
			timestamp=datetime(2026, 1, 1, 12, 5, 0),
			contact_a_id="a-2",
			contact_b_id="b-2",
			score=0.95,
			result_contact=result_contact,
			auto=True,
		),
	]

	log_path = tmp_path / "merge_log.json"
	export_log(entries, log_path)

	popped = undo_last_merge(log_path)
	assert popped is not None
	assert popped.contact_a_id == "a-2"
	assert popped.contact_b_id == "b-2"

	second = undo_last_merge(log_path)
	assert second is not None
	assert second.contact_a_id == "a-1"

	third = undo_last_merge(log_path)
	assert third is None
