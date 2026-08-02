import logging
import uuid
from typing import Any

from app.services.contacts_service import ContactsCorruptError, ContactsService, normalize_phone
from app.services.date_service import normalize_timestamp
from app.services.google_sheets_service import GoogleSheetsService

logger = logging.getLogger(__name__)
PENDING_CARNET = "Número no reconocido. Pendiente de solicitar fotografía del carnet."
SENT_CARNET = "Número no reconocido. Se solicitó fotografía del carnet."
FAILED_CARNET = "No se pudo solicitar el carnet. Reintentar envío."
IMAGE_PENDING = "Imagen recibida. Pendiente de verificación manual."


class CaseService:
    def __init__(self, storage: GoogleSheetsService, contacts: ContactsService, settings: Any):
        self.storage = storage
        self.contacts = contacts
        self.settings = settings

    def now(self) -> str:
        return normalize_timestamp(None, self.settings.timezone)

    def get(self, case_id: str) -> dict | None:
        return next((case for case in self.storage.list() if case["Caso"] == case_id), None)

    def inbound(self, phone: str, text: str | None = None,
                message_id: str | None = None, profile_name: str | None = None,
                media_id: str | None = None, timestamp: object = None,
                source: str = "mock") -> tuple[dict, bool, bool]:
        normalized = normalize_phone(phone)
        msg_id = message_id or str(uuid.uuid4())
        occurred_at = normalize_timestamp(timestamp, self.settings.timezone)
        try:
            known_name = self.contacts.all().get(normalized)
            contacts_healthy = True
        except ContactsCorruptError:
            known_name = None
            contacts_healthy = False

        result: dict[str, object] = {}

        def mutate(rows: list[dict]) -> None:
            for prior in rows:
                if msg_id in prior.get("_technical", {}).get("processed_message_ids", []):
                    result.update(case=prior, created=False, duplicate=True)
                    logger.info("Mensaje duplicado ignorado")
                    return
            case = next(
                (item for item in reversed(rows)
                 if item["Teléfono"] == normalized and item["Estado"] == "Por atender"),
                None,
            )
            created = case is None
            if created:
                numbers = [int(item["Caso"].split("-")[-1]) for item in rows
                           if str(item.get("Caso", "")).startswith("CASO-")]
                case_id = f"CASO-{max(numbers, default=0) + 1:06d}"
                technical = self._new_technical(
                    case_id, phone, normalized, known_name, contacts_healthy,
                    profile_name, occurred_at,
                )
                case = {
                    "Caso": case_id,
                    "Teléfono": normalized,
                    "Contacto": known_name or "Posible cliente nuevo",
                    "Apertura": occurred_at,
                    "Última actividad": occurred_at,
                    "Estado": "Por atender",
                    "Clasificación": "No identificado",
                    "Urgencia": "Normal",
                    "Resumen": "Pendiente de análisis IA",
                    "Acción pendiente": (
                        "Lista de contactos dañada. Revisar manualmente."
                        if not contacts_healthy else
                        ("Pendiente de análisis IA" if known_name else PENDING_CARNET)
                    ),
                    "_technical": technical,
                }
                rows.append(case)
                logger.info("Caso creado: %s", case_id)
            technical = case["_technical"]
            message = {
                "message_id": msg_id,
                "direction": "inbound",
                "type": "image" if media_id else "text",
                "timestamp": occurred_at,
                "source": source,
            }
            if text is not None:
                message["text"] = text[:self.settings.max_message_chars]
                technical["ai_pending"] = True
                technical["ai_last_requested_at"] = occurred_at
                technical["ai_debounce_version"] += 1
            if media_id:
                message["media_id"] = media_id
                technical["image_received"] = True
                if media_id not in technical["received_media_ids"]:
                    technical["received_media_ids"].append(media_id)
            technical["messages"].append(message)
            technical["processed_message_ids"].append(msg_id)
            case["Última actividad"] = occurred_at
            case["Acción pendiente"] = self.pending_action(case)
            result.update(case=case, created=created, duplicate=False)
            logger.info("Caso actualizado: %s", case["Caso"])

        self.storage.transaction(mutate)
        return result["case"], bool(result["created"]), bool(result["duplicate"])

    @staticmethod
    def _new_technical(case_id: str, original: str, normalized: str,
                       known_name: str | None, contacts_healthy: bool,
                       profile_name: str | None, timestamp: str) -> dict:
        return {
            "case_id": case_id, "phone_original": original,
            "phone_normalized": normalized, "contact_name": known_name,
            "recognized_contact": bool(known_name), "contacts_healthy": contacts_healthy,
            "messages": [], "processed_message_ids": [], "profile_name": profile_name,
            "carnet_requested": False, "carnet_request_in_progress": False,
            "carnet_request_sent_at": None, "image_received": False,
            "received_media_ids": [], "acknowledgement_sent": False,
            "acknowledgement_in_progress": False,
            "acknowledgement_sent_at": None, "human_replied": False,
            "human_replied_at": None, "closed_at": None, "ai_pending": False,
            "ai_last_requested_at": timestamp, "ai_last_completed_at": None,
            "ai_last_error": None, "ai_debounce_version": 0,
            "ai_suggested_question": None, "last_summary_manual_edit_at": None,
            "pending_send_errors": [], "last_automatic_message_at": None,
        }

    @staticmethod
    def pending_action(case: dict) -> str:
        tech = case["_technical"]
        if tech.get("pending_send_errors"):
            return FAILED_CARNET if not tech.get("recognized_contact") else "Error de envío. Reintentar."
        if not tech.get("contacts_healthy", True):
            return "Lista de contactos dañada. Revisar manualmente."
        if not tech.get("recognized_contact"):
            if tech.get("image_received"):
                return IMAGE_PENDING
            return SENT_CARNET if tech.get("carnet_requested") else PENDING_CARNET
        if tech.get("ai_suggested_question"):
            return tech["ai_suggested_question"]
        if tech.get("acknowledgement_sent"):
            return case.get("Acción pendiente") or "Mensaje automático enviado."
        return "Sin acción sugerida" if not tech.get("ai_pending") else "Pendiente de análisis IA"

    def update(self, case_id: str, **changes: object) -> dict:
        result = {}
        def mutate(rows: list[dict]) -> None:
            case = next(item for item in rows if item["Caso"] == case_id)
            case.update(changes)
            case["Última actividad"] = self.now()
            result.update(case)
        self.storage.transaction(mutate)
        return result

    def human(self, case_id: str, text: str | None = None,
              message_id: str | None = None) -> dict:
        result = {}
        now = self.now()
        def mutate(rows: list[dict]) -> None:
            case = next(item for item in rows if item["Caso"] == case_id)
            tech = case["_technical"]
            tech["human_replied"] = True
            tech["human_replied_at"] = now
            tech["acknowledgement_in_progress"] = False
            if text:
                tech["messages"].append({
                    "message_id": message_id or str(uuid.uuid4()), "direction": "outbound",
                    "type": "manual", "text": text, "timestamp": now, "source": "panel",
                })
            case["Última actividad"] = now
            result.update(case)
        self.storage.transaction(mutate)
        logger.info("Respuesta humana registrada: %s", case_id)
        return result

    def close(self, case_id: str) -> dict:
        result: dict = {}
        now = self.now()

        def mutate(rows: list[dict]) -> None:
            case = next((item for item in rows if item["Caso"] == case_id), None)
            if not case:
                raise KeyError(case_id)
            case["Estado"] = "Atendido"
            case["Última actividad"] = now
            case["_technical"]["closed_at"] = now
            case["_technical"]["acknowledgement_in_progress"] = False
            case["_technical"]["carnet_request_in_progress"] = False
            result.update(case)

        self.storage.transaction(mutate)
        return result

    def edit_fields(self, case_id: str, changes: dict[str, object],
                    manual_summary: bool = False) -> dict:
        result: dict = {}
        now = self.now()

        def mutate(rows: list[dict]) -> None:
            case = next((item for item in rows if item["Caso"] == case_id), None)
            if not case:
                raise KeyError(case_id)
            case.update(changes)
            case["Última actividad"] = now
            if manual_summary:
                case["_technical"]["last_summary_manual_edit_at"] = now
            result.update(case)

        self.storage.transaction(mutate)
        return result

    def confirm(self, case_id: str, name: str) -> dict:
        case = self.get(case_id)
        if not case:
            raise KeyError(case_id)
        self.contacts.add(case["Teléfono"], name)
        now = self.now()
        def mutate(rows: list[dict]) -> None:
            for item in rows:
                if item["Teléfono"] == case["Teléfono"] and item["Estado"] == "Por atender":
                    item["Contacto"] = name
                    item["Última actividad"] = now
                    item["_technical"]["contact_name"] = name
                    item["_technical"]["recognized_contact"] = True
                    item["_technical"]["carnet_request_in_progress"] = False
                    item["_technical"]["pending_send_errors"] = []
                    item["Acción pendiente"] = self.pending_action(item)
        self.storage.transaction(mutate)
        return self.get(case_id)
