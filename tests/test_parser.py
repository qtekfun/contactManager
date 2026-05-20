"""Tests for parser.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from contactflow.parser import load_vcf_files


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_vcf(tmp_path: Path, name: str, content: str) -> Path:
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


VCARD_A = """\
BEGIN:VCARD
VERSION:3.0
UID:uid-001
FN:Alice Foo
TEL:+34600000001
EMAIL:alice@example.com
END:VCARD
"""

VCARD_B = """\
BEGIN:VCARD
VERSION:3.0
UID:uid-002
FN:Bob Bar
TEL:+34600000002
END:VCARD
"""

VCARD_C = """\
BEGIN:VCARD
VERSION:3.0
UID:uid-003
FN:Carol Baz
EMAIL:carol@example.com
END:VCARD
"""

VCARD_A_DUP = """\
BEGIN:VCARD
VERSION:3.0
UID:uid-001
FN:Alice Foo (duplicate)
TEL:+34600000001
END:VCARD
"""

VCARD_NO_FN = """\
BEGIN:VCARD
VERSION:3.0
UID:uid-004
TEL:+34600000004
END:VCARD
"""


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_load_single_file_three_contacts(tmp_path):
    vcf = _write_vcf(tmp_path, "contacts.vcf", VCARD_A + VCARD_B + VCARD_C)
    contacts = load_vcf_files([vcf])
    assert len(contacts) == 3
    names = {c.get_name() for c in contacts}
    assert "Alice Foo" in names
    assert "Bob Bar" in names
    assert "Carol Baz" in names


def test_dedup_by_uid_across_files(tmp_path):
    file1 = _write_vcf(tmp_path, "a.vcf", VCARD_A + VCARD_B)
    # file2 contains VCARD_A again (same UID) plus a new contact
    file2 = _write_vcf(tmp_path, "b.vcf", VCARD_A_DUP + VCARD_C)
    contacts = load_vcf_files([file1, file2])
    assert len(contacts) == 3  # uid-001 counted once
    names = [c.get_name() for c in contacts]
    assert names.count("Alice Foo") == 1


def test_malformed_vcard_missing_fn_does_not_crash(tmp_path):
    vcf = _write_vcf(tmp_path, "bad.vcf", VCARD_NO_FN)
    contacts = load_vcf_files([vcf])
    assert len(contacts) == 1
    assert contacts[0].full_name == []


def test_source_set_to_filename(tmp_path):
    vcf = _write_vcf(tmp_path, "myfile.vcf", VCARD_A)
    contacts = load_vcf_files([vcf])
    assert contacts[0].phones[0].source == "myfile.vcf"

