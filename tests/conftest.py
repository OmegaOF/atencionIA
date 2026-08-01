from types import SimpleNamespace

import pytest

from app.services.case_service import CaseService
from app.services.contacts_service import ContactsService
from app.services.excel_service import ExcelService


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
    excel = ExcelService(tmp_path / "cases.xlsx", tmp_path / "backups", 2, 0.01, 3)
    contacts = ContactsService(tmp_path / "contacts.json")
    cases = CaseService(excel, contacts, settings)
    return settings, excel, contacts, cases


class FakeWhatsApp:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls: list[tuple[str, str]] = []

    async def send_text(self, phone: str, text: str) -> str:
        self.calls.append((phone, text))
        if self.fail:
            raise RuntimeError("fallo simulado")
        return f"sent-{len(self.calls)}"
