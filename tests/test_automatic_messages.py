import pytest

from app.services.automatic_messages_service import AutomaticMessages
from app.services.case_service import FAILED_CARNET, SENT_CARNET
from tests.conftest import FakeWhatsApp


@pytest.mark.asyncio
async def test_carnet_is_sent_once(env):
    settings, _, _, cases = env
    case, _, _ = cases.inbound("77712345", "hola", "one")
    whatsapp = FakeWhatsApp()
    service = AutomaticMessages(settings, cases, whatsapp)
    assert await service.request_carnet(case["Caso"])
    assert not await service.request_carnet(case["Caso"])
    current = cases.get(case["Caso"])
    assert len(whatsapp.calls) == 1
    assert current["_technical"]["carnet_requested"]
    assert current["Acción pendiente"] == SENT_CARNET


@pytest.mark.asyncio
async def test_carnet_failure_and_retry(env):
    settings, _, _, cases = env
    case, _, _ = cases.inbound("77712345", "hola", "one")
    whatsapp = FakeWhatsApp(fail=True)
    service = AutomaticMessages(settings, cases, whatsapp)
    assert not await service.request_carnet(case["Caso"])
    assert cases.get(case["Caso"])["Acción pendiente"] == FAILED_CARNET
    whatsapp.fail = False
    assert await service.request_carnet(case["Caso"])
    assert len(whatsapp.calls) == 2
    assert cases.get(case["Caso"])["Acción pendiente"] == SENT_CARNET


@pytest.mark.asyncio
async def test_acknowledgement_with_meta_timestamp(env):
    settings, _, _, cases = env
    settings.ack_delay_minutes = 10
    case, _, _ = cases.inbound("59170000001", "hola", "meta-one", timestamp="1710000000")
    whatsapp = FakeWhatsApp()
    service = AutomaticMessages(settings, cases, whatsapp)
    sent = await service.check()
    assert sent == [case["Caso"]]
    assert cases.get(case["Caso"])["_technical"]["acknowledgement_sent"]


@pytest.mark.asyncio
async def test_unknown_never_gets_acknowledgement(env):
    settings, _, _, cases = env
    settings.ack_delay_minutes = 0
    cases.inbound("77712345", "hola", "one")
    whatsapp = FakeWhatsApp()
    await AutomaticMessages(settings, cases, whatsapp).check()
    assert whatsapp.calls == []

@pytest.mark.asyncio
async def test_human_response_cancels_acknowledgement_claim(env):
    import asyncio
    settings, _, _, cases = env
    settings.ack_delay_minutes = 0
    case, _, _ = cases.inbound("59170000001", "hola", "one")
    whatsapp = FakeWhatsApp()
    service = AutomaticMessages(settings, cases, whatsapp)
    task = asyncio.create_task(service.check())
    await asyncio.sleep(0)
    cases.human(case["Caso"])
    assert await task == []
    assert whatsapp.calls == []
    assert not cases.get(case["Caso"])["_technical"]["acknowledgement_in_progress"]


@pytest.mark.asyncio
async def test_close_cancels_acknowledgement_claim(env):
    import asyncio
    settings, _, _, cases = env
    settings.ack_delay_minutes = 0
    case, _, _ = cases.inbound("59170000001", "hola", "one")
    whatsapp = FakeWhatsApp()
    service = AutomaticMessages(settings, cases, whatsapp)
    task = asyncio.create_task(service.check())
    await asyncio.sleep(0)
    cases.close(case["Caso"])
    assert await task == []
    assert whatsapp.calls == []


@pytest.mark.asyncio
async def test_acknowledgement_failure_releases_claim(env):
    settings, _, _, cases = env
    settings.ack_delay_minutes = 0
    case, _, _ = cases.inbound("59170000001", "hola", "one")
    service = AutomaticMessages(settings, cases, FakeWhatsApp(fail=True))
    assert await service.check() == []
    assert not cases.get(case["Caso"])["_technical"]["acknowledgement_in_progress"]


def test_restart_releases_old_claims(env):
    settings, storage, _, cases = env
    case, _, _ = cases.inbound("59170000001", "hola", "one")
    case["_technical"]["acknowledgement_in_progress"] = True
    case["_technical"]["carnet_request_in_progress"] = True
    storage.save_case(case)
    AutomaticMessages(settings, cases, FakeWhatsApp()).release_stale_claims()
    current = cases.get(case["Caso"])["_technical"]
    assert not current["acknowledgement_in_progress"]
    assert not current["carnet_request_in_progress"]


@pytest.mark.asyncio
async def test_confirm_contact_cancels_carnet_claim(env):
    import asyncio
    settings, _, _, cases = env
    case, _, _ = cases.inbound("77712345", "hola", "one")
    whatsapp = FakeWhatsApp()
    service = AutomaticMessages(settings, cases, whatsapp)
    task = asyncio.create_task(service.request_carnet(case["Caso"]))
    await asyncio.sleep(0)
    cases.confirm(case["Caso"], "Confirmado")
    assert not await task
    assert whatsapp.calls == []
    current = cases.get(case["Caso"])
    assert current["Contacto"] == "Confirmado"
    assert not current["_technical"]["carnet_requested"]
