import asyncio
import json
import logging
from typing import Any, Awaitable, Callable

from app.models import AIResult
from app.prompts.case_analysis_prompt import SYSTEM_PROMPT
from app.services.privacy_service import anonymize

logger = logging.getLogger(__name__)


class AIAnalysisService:
    def __init__(self, settings: Any, ollama):
        self.settings = settings
        self.ollama = ollama
        self.lock = asyncio.Lock()

    def parse(self, text: str) -> AIResult:
        start = text.find("{")
        if start < 0:
            raise ValueError("JSON ausente")
        depth = 0
        quoted = False
        escaped = False
        for index, character in enumerate(text[start:], start):
            if character == '"' and not escaped:
                quoted = not quoted
            if not quoted:
                if character == "{":
                    depth += 1
                elif character == "}":
                    depth -= 1
                    if depth == 0:
                        return AIResult.model_validate(json.loads(text[start:index + 1]))
            escaped = character == "\\" and not escaped
        raise ValueError("JSON incompleto")

    async def analyze(self, messages: list[dict], name: str = "") -> AIResult:
        if self.settings.ai_provider == "disabled":
            raise RuntimeError("IA deshabilitada")
        prompt = SYSTEM_PROMPT + "\nCONVERSACIÓN:\n" + anonymize(
            messages, name, self.settings.ai_max_conversation_chars
        )
        async with self.lock:
            last_error: Exception | None = None
            for _ in range(2):
                try:
                    return self.parse(await self.ollama.generate(prompt))
                except Exception as exc:
                    last_error = exc
                    prompt += "\nCorrige y devuelve solo JSON válido."
            raise RuntimeError(f"IA inválida: {last_error}")


class DebouncedAIManager:
    def __init__(self, settings: Any, cases, analyzer: AIAnalysisService):
        self.settings = settings
        self.cases = cases
        self.analyzer = analyzer
        self.tasks: dict[str, asyncio.Task] = {}

    def schedule(self, case_id: str, version: int) -> None:
        previous = self.tasks.pop(case_id, None)
        if previous and not previous.done():
            previous.cancel()
        self.tasks[case_id] = asyncio.create_task(self._wait_and_run(case_id, version))
        logger.info("IA encolada: %s versión %s", case_id, version)

    async def _wait_and_run(self, case_id: str, version: int) -> None:
        try:
            await asyncio.sleep(self.settings.ai_debounce_seconds)
            await self.run_now(case_id, version)
        except asyncio.CancelledError:
            logger.debug("Debounce anterior cancelado: %s", case_id)

    async def run_now(self, case_id: str, version: int | None = None) -> bool:
        case = self.cases.get(case_id)
        if not case:
            return False
        tech = case["_technical"]
        expected = tech["ai_debounce_version"] if version is None else version
        try:
            logger.info("IA iniciada: %s", case_id)
            result = await self.analyzer.analyze(tech["messages"], tech.get("contact_name") or "")
        except Exception as exc:
            logger.error("Fallo de IA para %s: %s", case_id, exc)
            def fail(rows: list[dict]) -> None:
                current = next(item for item in rows if item["Caso"] == case_id)
                if current["_technical"]["ai_debounce_version"] != expected:
                    return
                current["_technical"]["ai_last_error"] = str(exc)
                current["_technical"]["ai_pending"] = True
                if current["_technical"].get("recognized_contact"):
                    current["Acción pendiente"] = "Revisar conversación manualmente."
            self.cases.storage.transaction(fail)
            return False
        def apply(rows: list[dict]) -> None:
            current = next(item for item in rows if item["Caso"] == case_id)
            current_tech = current["_technical"]
            if current_tech["ai_debounce_version"] != expected:
                logger.info("Resultado antiguo de IA descartado: %s", case_id)
                return
            manual = current_tech.get("last_summary_manual_edit_at")
            requested = current_tech.get("ai_last_requested_at", "")
            if not manual or manual <= requested:
                current["Resumen"] = result.resumen[:self.settings.ai_max_summary_chars]
            order = ["Deuda general", "Bono", "Aguinaldo"]
            combined = " + ".join(item for item in order if item in result.clasificaciones)
            current["Clasificación"] = combined or result.clasificaciones[0]
            current["Urgencia"] = result.urgencia
            current_tech["ai_suggested_question"] = result.pregunta_sugerida
            current_tech["ai_pending"] = False
            current_tech["ai_last_completed_at"] = self.cases.now()
            current_tech["ai_last_error"] = None
            current["Acción pendiente"] = self.cases.pending_action(current)
        self.cases.storage.transaction(apply)
        logger.info("IA completada: %s", case_id)
        return True

    def recover(self) -> None:
        for case in self.cases.storage.list():
            tech = case["_technical"]
            if tech.get("ai_pending"):
                self.schedule(case["Caso"], tech.get("ai_debounce_version", 0))

    async def stop(self) -> None:
        for task in self.tasks.values():
            task.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks.values(), return_exceptions=True)
        self.tasks.clear()
