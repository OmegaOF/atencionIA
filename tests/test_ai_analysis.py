import asyncio

import pytest

from app.services.ai_analysis_service import AIAnalysisService, DebouncedAIManager


class FakeOllama:
    def __init__(self, response=None, error=None):
        self.calls = 0
        self.response = response or '{"resumen":"Resumen","motivo_principal":"Consulta","clasificaciones":["Consulta"],"urgencia":"Normal","razon_urgencia":null,"pregunta_sugerida":"Preguntar monto"}'
        self.error = error

    async def generate(self, prompt):
        self.calls += 1
        if self.error:
            raise self.error
        return self.response


@pytest.mark.asyncio
async def test_three_messages_debounce_to_one_ai_call(env):
    settings, _, _, cases = env
    settings.ai_provider = "ollama"
    ollama = FakeOllama()
    manager = DebouncedAIManager(settings, cases, AIAnalysisService(settings, ollama))
    for index in range(3):
        case, _, _ = cases.inbound("59170000001", f"parte {index}", f"m{index}")
        manager.schedule(case["Caso"], case["_technical"]["ai_debounce_version"])
        await asyncio.sleep(0.005)
    await asyncio.sleep(0.08)
    assert ollama.calls == 1
    assert cases.get(case["Caso"])["Resumen"] == "Resumen"
    await manager.stop()


@pytest.mark.asyncio
async def test_ai_does_not_replace_unknown_image_action(env):
    settings, _, _, cases = env
    settings.ai_provider = "ollama"
    case, _, _ = cases.inbound("77712345", media_id="img", message_id="img1")
    case, _, _ = cases.inbound("77712345", text="consulta", message_id="txt1")
    manager = DebouncedAIManager(settings, cases, AIAnalysisService(settings, FakeOllama()))
    await manager.run_now(case["Caso"])
    assert cases.get(case["Caso"])["Acción pendiente"].startswith("Imagen recibida")


@pytest.mark.asyncio
async def test_invalid_classification_becomes_unidentified(env):
    settings, _, _, _ = env
    settings.ai_provider = "ollama"
    response = '{"resumen":"Válido","motivo_principal":"x","clasificaciones":["Inventada"],"urgencia":"Normal","razon_urgencia":null,"pregunta_sugerida":null}'
    result = await AIAnalysisService(settings, FakeOllama(response)).analyze([])
    assert result.clasificaciones == ["No identificado"]


@pytest.mark.asyncio
async def test_disabled_and_disconnected_ai(env):
    settings, _, _, _ = env
    with pytest.raises(RuntimeError, match="deshabilitada"):
        await AIAnalysisService(settings, FakeOllama()).analyze([])
    settings.ai_provider = "ollama"
    with pytest.raises(RuntimeError, match="IA inválida"):
        await AIAnalysisService(settings, FakeOllama(error=ConnectionError())).analyze([])
