import logging
from typing import Literal

logger = logging.getLogger(__name__)

from pydantic import BaseModel, Field, field_validator

ALLOWED_CLASSIFICATIONS = {
    "Deuda general", "Bono", "Aguinaldo", "Consulta", "Reclamo",
    "Recordatorio", "No identificado",
}


class AIResult(BaseModel):
    resumen: str = Field(min_length=1, max_length=800)
    motivo_principal: str = Field(default="", max_length=300)
    clasificaciones: list[str] = Field(min_length=1)
    urgencia: Literal["Normal", "Importante", "Urgente"] = "Normal"
    razon_urgencia: str | None = Field(default=None, max_length=300)
    pregunta_sugerida: str | None = Field(default=None, max_length=500)

    @field_validator("resumen")
    @classmethod
    def summary_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("El resumen no puede estar vacío")
        return value.strip()

    @field_validator("clasificaciones", mode="before")
    @classmethod
    def normalize_classifications(cls, value: object) -> list[str]:
        values = value if isinstance(value, list) else []
        valid = [item for item in values if item in ALLOWED_CLASSIFICATIONS]
        if not valid:
            logger.warning("Clasificación de Ollama desconocida; se usará No identificado")
            return ["No identificado"]
        return valid


class MockMessage(BaseModel):
    phone: str
    name: str | None = None
    text: str
    message_id: str | None = None
    timestamp: str | int | float | None = None


class MockImage(BaseModel):
    phone: str
    name: str | None = None
    media_id: str | None = None
    message_id: str | None = None
    timestamp: str | int | float | None = None


class HumanResponse(BaseModel):
    case_id: str
    text: str | None = None
    mark_only: bool = True
