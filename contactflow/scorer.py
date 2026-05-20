"""Composite duplicate scoring engine."""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from typing import Iterable

from rapidfuzz import fuzz

from contactflow.models import Contact, DuplicatePair


def _first_name_token(contact: Contact) -> str:
	"""Return first token of normalized name key (or empty token)."""
	key = _name_key(contact)
	return key.split()[0] if key else ""


def _name_key(contact: Contact) -> str:
	"""Get scoring name key populated by normaliser; fallback to lowercase name."""
	key = getattr(contact, "_name_key", "")
	if key:
		return key
	return contact.get_name().strip().lower()


def _values(fields: Iterable) -> list[str]:
	return [f.value for f in fields if getattr(f, "value", "")]


def _name_score(a: Contact, b: Contact) -> float:
	a_key = _name_key(a)
	b_key = _name_key(b)
	if not a_key or not b_key:
		return 0.0
	return fuzz.token_sort_ratio(a_key, b_key) / 100.0


def _exact_overlap(a_values: list[str], b_values: list[str]) -> bool:
	if not a_values or not b_values:
		return False
	return bool(set(a_values) & set(b_values))


def _phone_score(a: Contact, b: Contact) -> float:
	a_phones = _values(a.phones)
	b_phones = _values(b.phones)
	if not a_phones or not b_phones:
		return 0.0
	return 1.0 if _exact_overlap(a_phones, b_phones) else 0.0


def _email_score(a: Contact, b: Contact) -> float:
	a_emails = [v.lower() for v in _values(a.emails)]
	b_emails = [v.lower() for v in _values(b.emails)]
	if not a_emails or not b_emails:
		return 0.0
	return 1.0 if _exact_overlap(a_emails, b_emails) else 0.0


def score_pair(a: Contact, b: Contact) -> float:
	"""Return duplicate score in [0.0, 1.0] for a pair of contacts."""
	name = _name_score(a, b)
	phone = _phone_score(a, b)
	email = _email_score(a, b)

	# Hard override for strongest identity evidence.
	if phone == 1.0 and email == 1.0:
		return 1.0

	score = 0.40 * name + 0.40 * phone + 0.20 * email
	return max(0.0, min(1.0, score))


def find_candidate_pairs(contacts: list[Contact], thresholds: dict) -> list[DuplicatePair]:
	"""Find scored candidate duplicate pairs using blocking + contact indexes."""
	review_threshold = float(thresholds.get("review_threshold", 0.65))

	# Block by first name token to avoid O(n^2) over all contacts.
	blocks: dict[str, list[int]] = defaultdict(list)
	for idx, contact in enumerate(contacts):
		blocks[_first_name_token(contact)].append(idx)

	pair_indexes: set[tuple[int, int]] = set()

	# Within-block candidates
	for block_members in blocks.values():
		if len(block_members) < 2:
			continue
		for i, j in combinations(block_members, 2):
			pair_indexes.add((min(i, j), max(i, j)))

	# Cross-block candidates from shared phone/email indexes.
	phone_index: dict[str, list[int]] = defaultdict(list)
	email_index: dict[str, list[int]] = defaultdict(list)

	for idx, contact in enumerate(contacts):
		for phone in set(_values(contact.phones)):
			phone_index[phone].append(idx)
		for email in {v.lower() for v in _values(contact.emails)}:
			email_index[email].append(idx)

	for members in phone_index.values():
		if len(members) < 2:
			continue
		for i, j in combinations(members, 2):
			pair_indexes.add((min(i, j), max(i, j)))

	for members in email_index.values():
		if len(members) < 2:
			continue
		for i, j in combinations(members, 2):
			pair_indexes.add((min(i, j), max(i, j)))

	pairs: list[DuplicatePair] = []
	for i, j in pair_indexes:
		a = contacts[i]
		b = contacts[j]
		score = score_pair(a, b)
		if score < review_threshold:
			continue
		pairs.append(DuplicatePair(contact_a=a, contact_b=b, score=score, auto_merged=False))

	pairs.sort(key=lambda p: p.score, reverse=True)
	return pairs
