import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.services.case_service import FAILED_CARNET
from app.templates.automatic_messages import acknowledgement, carnet_message

logger = logging.getLogger(__name__)


class AutomaticMessages:
    def __init__(self, settings: Any, cases, whatsapp):
        self.settings = settings
        self.cases = cases
        self.whatsapp = whatsapp

    def release_stale_claims(self) -> None:
        """A process restart makes every in-memory send claim stale."""
        def release(rows: list[dict]) -> None:
            for case in rows:
                technical = case["_technical"]
                technical["acknowledgement_in_progress"] = False
                technical["carnet_request_in_progress"] = False
        self.cases.storage.transaction(release)

    async def request_carnet(self, case_id: str) -> bool:
        claim = {"accepted": False, "phone": ""}

        def reserve(rows: list[dict]) -> None:
            case = next(item for item in rows if item["Caso"] == case_id)
            technical = case["_technical"]
            if (case["Estado"] != "Por atender"
                    or technical.get("recognized_contact")
                    or not technical.get("contacts_healthy", True)
                    or technical.get("carnet_requested")
                    or technical.get("carnet_request_in_progress")):
                return
            technical["carnet_request_in_progress"] = True
            technical["pending_send_errors"] = []
            claim.update(accepted=True, phone=case["Teléfono"])

        self.cases.storage.transaction(reserve)
        if not claim["accepted"]:
            return False
        await asyncio.sleep(0)
        if not self._carnet_claim_is_valid(case_id):
            return False

        now = datetime.now(ZoneInfo(self.settings.timezone))
        message = carnet_message(now)
        try:
            message_id = await self.whatsapp.send_text(claim["phone"], message)
        except Exception as exc:
            logger.error("Fallo al solicitar carnet para %s: %s", case_id, exc)
            self._finish_carnet_failure(case_id, str(exc))
            return False

        timestamp = self.cases.now()
        recorded = {"value": False}

        def success(rows: list[dict]) -> None:
            case = next(item for item in rows if item["Caso"] == case_id)
            technical = case["_technical"]
            if (case["Estado"] != "Por atender"
                    or technical.get("recognized_contact")
                    or not technical.get("carnet_request_in_progress")):
                technical["carnet_request_in_progress"] = False
                return
            technical["carnet_request_in_progress"] = False
            technical["carnet_requested"] = True
            technical["carnet_request_sent_at"] = timestamp
            technical["pending_send_errors"] = []
            technical["messages"].append({
                "message_id": message_id, "direction": "outbound", "type": "system",
                "text": message, "timestamp": timestamp, "source": "automatic",
            })
            case["Acción pendiente"] = self.cases.pending_action(case)
            recorded["value"] = True

        self.cases.storage.transaction(success)
        if recorded["value"]:
            logger.info("Solicitud de carnet enviada: %s", case_id)
        return recorded["value"]

    def _carnet_claim_is_valid(self, case_id: str) -> bool:
        valid = {"value": False}

        def check(rows: list[dict]) -> None:
            case = next(item for item in rows if item["Caso"] == case_id)
            technical = case["_technical"]
            valid["value"] = bool(
                case["Estado"] == "Por atender"
                and not technical.get("recognized_contact")
                and technical.get("carnet_request_in_progress")
            )

        self.cases.storage.transaction(check)
        return valid["value"]

    def _finish_carnet_failure(self, case_id: str, error: str) -> None:
        def fail(rows: list[dict]) -> None:
            case = next(item for item in rows if item["Caso"] == case_id)
            technical = case["_technical"]
            technical["carnet_request_in_progress"] = False
            if case["Estado"] == "Por atender" and not technical.get("recognized_contact"):
                technical["pending_send_errors"] = [error]
                case["Acción pendiente"] = FAILED_CARNET

        self.cases.storage.transaction(fail)

    async def check(self) -> list[str]:
        sent: list[str] = []
        now = datetime.now(ZoneInfo(self.settings.timezone))
        for snapshot in self.cases.storage.list():
            case_id = snapshot["Caso"]
            claim = {"accepted": False, "phone": ""}

            def reserve(rows: list[dict]) -> None:
                case = next(item for item in rows if item["Caso"] == case_id)
                technical = case["_technical"]
                opened = datetime.fromisoformat(case["Apertura"])
                eligible = (
                    case["Estado"] == "Por atender"
                    and technical.get("recognized_contact")
                    and not technical.get("carnet_requested")
                    and not technical.get("human_replied")
                    and not technical.get("acknowledgement_sent")
                    and not technical.get("acknowledgement_in_progress")
                    and now - opened >= timedelta(minutes=self.settings.ack_delay_minutes)
                )
                if eligible:
                    technical["acknowledgement_in_progress"] = True
                    claim.update(accepted=True, phone=case["Teléfono"])

            self.cases.storage.transaction(reserve)
            if not claim["accepted"]:
                continue
            await asyncio.sleep(0)
            if not self._acknowledgement_claim_is_valid(case_id):
                continue

            message = acknowledgement(now)
            try:
                message_id = await self.whatsapp.send_text(claim["phone"], message)
            except Exception as exc:
                logger.error("Fallo de confirmación automática para %s: %s", case_id, exc)
                self._release_acknowledgement_claim(case_id)
                continue

            timestamp = self.cases.now()

            def finish(rows: list[dict]) -> None:
                case = next(item for item in rows if item["Caso"] == case_id)
                technical = case["_technical"]
                if (case["Estado"] != "Por atender" or technical.get("human_replied")
                        or not technical.get("acknowledgement_in_progress")):
                    technical["acknowledgement_in_progress"] = False
                    return
                technical["acknowledgement_in_progress"] = False
                technical["acknowledgement_sent"] = True
                technical["acknowledgement_sent_at"] = timestamp
                technical["messages"].append({
                    "message_id": message_id, "direction": "outbound", "type": "system",
                    "text": message, "timestamp": timestamp, "source": "automatic",
                })
                case["Acción pendiente"] = f"Mensaje automático enviado a las {now:%H:%M}."
                sent.append(case_id)

            self.cases.storage.transaction(finish)
        return sent

    def _acknowledgement_claim_is_valid(self, case_id: str) -> bool:
        valid = {"value": False}

        def check(rows: list[dict]) -> None:
            case = next(item for item in rows if item["Caso"] == case_id)
            technical = case["_technical"]
            valid["value"] = bool(
                case["Estado"] == "Por atender"
                and not technical.get("human_replied")
                and not technical.get("acknowledgement_sent")
                and technical.get("acknowledgement_in_progress")
            )

        self.cases.storage.transaction(check)
        return valid["value"]

    def _release_acknowledgement_claim(self, case_id: str) -> None:
        def release(rows: list[dict]) -> None:
            case = next(item for item in rows if item["Caso"] == case_id)
            case["_technical"]["acknowledgement_in_progress"] = False

        self.cases.storage.transaction(release)
