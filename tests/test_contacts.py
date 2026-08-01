import json

import pytest

from app.services.contacts_service import ContactsCorruptError, ContactsService


def test_csv_vcf_imports_avoid_duplicates(env):
    _, _, contacts, _ = env
    csv_rows = contacts.preview_csv("nombre,telefono\nJuan,+591 711-11111\n")
    assert contacts.import_rows(csv_rows) == 1
    assert contacts.import_rows(csv_rows) == 0
    vcf_rows = contacts.preview_vcf(
        "BEGIN:VCARD\nFN:Eva\nTEL:+59172222222\nEND:VCARD"
    )
    assert contacts.import_rows(vcf_rows) == 1


def test_corrupt_contacts_backed_up_and_blocks_automations(tmp_path):
    path = tmp_path / "contacts.json"
    path.write_text("{broken", encoding="utf-8")
    contacts = ContactsService(path)
    with pytest.raises(ContactsCorruptError):
        contacts.all()
    assert contacts.corrupt
    assert contacts.corrupt_backup is not None
    assert contacts.corrupt_backup.read_text(encoding="utf-8") == "{broken"
    assert path.read_text(encoding="utf-8") == "{broken"
    assert not contacts.status()["healthy"]
