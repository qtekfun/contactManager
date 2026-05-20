"""Tests for scorer.py."""

from __future__ import annotations

from contactflow.models import Contact, ContactField
from contactflow.normaliser import normalise_contact
from contactflow.scorer import find_candidate_pairs, score_pair


def _contact(name: str = "", phones: list[str] | None = None, emails: list[str] | None = None) -> Contact:
	phones = phones or []
	emails = emails or []
	return Contact(
		full_name=[ContactField(value=name, source="test.vcf")] if name else [],
		phones=[ContactField(value=v, source="test.vcf") for v in phones],
		emails=[ContactField(value=v, source="test.vcf") for v in emails],
	)


def test_identical_contacts_score_one():
	a = normalise_contact(_contact("Alice Smith", ["+34600000001"], ["alice@example.com"]))
	b = normalise_contact(_contact("Alice Smith", ["+34600000001"], ["alice@example.com"]))
	assert score_pair(a, b) == 1.0


def test_same_phone_different_name_score_at_least_point_40():
	a = normalise_contact(_contact("Alice Smith", ["+34600000001"], []))
	b = normalise_contact(_contact("Completely Different", ["+34600000001"], []))
	assert score_pair(a, b) >= 0.40


def test_completely_different_contacts_below_review_threshold():
	a = normalise_contact(_contact("Alice Smith", ["+34600000001"], ["alice@example.com"]))
	b = normalise_contact(_contact("Bob Jones", ["+12025550123"], ["bob@example.net"]))
	assert score_pair(a, b) < 0.65


def test_phone_email_override_returns_one():
	a = normalise_contact(_contact("A Name", ["+34600000001"], ["same@example.com"]))
	b = normalise_contact(_contact("Very Different Name", ["+34600000001"], ["same@example.com"]))
	assert score_pair(a, b) == 1.0


def test_find_candidate_pairs_uses_blocking_and_shared_indexes():
	contacts = [
		normalise_contact(_contact("Alice Smith", ["+34600000001"], ["alice@example.com"])),
		normalise_contact(_contact("Alice Smyth", ["+34600000002"], ["alice.s@example.com"])),
		# Different name block, but shared phone with first contact -> cross-block candidate
		normalise_contact(_contact("Bob Jones", ["+34600000001"], ["bob@example.com"])),
		normalise_contact(_contact("Charlie Brown", ["+12025550123"], ["charlie@example.net"])),
	]

	pairs = find_candidate_pairs(
		contacts,
		thresholds={"auto_merge_threshold": 0.90, "review_threshold": 0.35},
	)

	ids = {(p.contact_a.id, p.contact_b.id) for p in pairs}
	# Alice Smith vs Bob Jones should appear due to shared phone index.
	assert (contacts[0].id, contacts[2].id) in ids or (contacts[2].id, contacts[0].id) in ids
