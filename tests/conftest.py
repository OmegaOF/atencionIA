from types import SimpleNamespace

import pytest

from app.services.case_service import CaseService
from app.services.contacts_service import ContactsService


class FakeSheetsStorage:
    """In-memory Google Sheets double; pytest never uses credentials or the network."""

    def __init__(self, *args, **kwargs):
        self.rows = []

    def list(self):
        import copy
        return copy.deepcopy(self.rows)

    def transaction(self, operation):
        import copy
        rows = copy.deepcopy(self.rows)
        result = operation(rows)
        ids = [row["Caso"] for row in rows]
        if len(ids) != len(set(ids)):
            raise ValueError("identificadores duplicados")
        self.rows = rows
        return result

    def save_case(self, case):
        def save(rows):
            for index, row in enumerate(rows):
                if row["Caso"] == case["Caso"]:
                    rows[index] = case
                    return
            rows.append(case)
        self.transaction(save)

    def clear(self):
        self.rows.clear()


@pytest.fixture
def settings(tmp_path):
    return SimpleNamespace(
        timezone="America/La_Paz", max_message_chars=5000,
        ack_delay_minutes=10, ai_provider="disabled",
        ai_max_conversation_chars=12000, ai_max_summary_chars=800,
        ai_debounce_seconds=0.03,
    )


@pytest.fixture
def env(tmp_path, settings):
    storage = FakeSheetsStorage()
    contacts = ContactsService(tmp_path / "contacts.json")
    cases = CaseService(storage, contacts, settings)
    return settings, storage, contacts, cases


class FakeWhatsApp:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls: list[tuple[str, str]] = []

    async def send_text(self, phone: str, text: str) -> str:
        self.calls.append((phone, text))
        if self.fail:
            raise RuntimeError("fallo simulado")
        return f"sent-{len(self.calls)}"
