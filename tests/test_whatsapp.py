from types import SimpleNamespace

import pytest

from app.services.whatsapp_service import WhatsAppService


def whatsapp_settings(mode: str):
    return SimpleNamespace(
        meta_send_mode=mode, meta_validate_signature=False, meta_app_secret="",
        meta_access_token="", meta_phone_number_id="", meta_graph_api_version="",
    )


@pytest.mark.asyncio
async def test_mock_send_returns_id_without_http(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("No debe construirse un cliente HTTP")
    monkeypatch.setattr("app.services.whatsapp_service.httpx.AsyncClient", forbidden)
    message_id = await WhatsAppService(whatsapp_settings("mock")).send_text(
        "59170000001", "mensaje de prueba"
    )
    assert message_id.startswith("mock-message-")


@pytest.mark.asyncio
async def test_real_send_requires_credentials():
    with pytest.raises(RuntimeError, match="Credenciales de Meta incompletas"):
        await WhatsAppService(whatsapp_settings("real")).send_text(
            "59170000001", "mensaje"
        )


@pytest.mark.asyncio
async def test_mock_mode_allows_automatic_acknowledgement(env):
    from app.services.automatic_messages_service import AutomaticMessages
    settings, _, _, cases = env
    settings.ack_delay_minutes = 0
    settings.meta_send_mode = "mock"
    settings.meta_validate_signature = False
    settings.meta_app_secret = ""
    case, _, _ = cases.inbound("59170000001", "hola", "known")
    service = AutomaticMessages(settings, cases, WhatsAppService(settings))
    assert await service.check() == [case["Caso"]]
    current = cases.get(case["Caso"])
    assert current["_technical"]["acknowledgement_sent"]
    assert current["_technical"]["messages"][-1]["message_id"].startswith(
        "mock-message-"
    )
