from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)
T = TypeVar("T")
HEADERS = [
    "Caso", "Teléfono", "Contacto", "Apertura", "Última actividad", "Estado",
    "Clasificación", "Urgencia", "Resumen", "Acción pendiente", "Datos técnicos",
]
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


class GoogleSheetsService:
    """Case storage backed exclusively by one worksheet in Google Sheets."""

    def __init__(self, spreadsheet_id: str, worksheet: str,
                 service_account_file: Path | str | None = None,
                 retries: int = 3, retry_seconds: float = 1,
                 api=None):
        if not spreadsheet_id:
            raise ValueError("GOOGLE_SHEETS_ID es obligatorio")
        self.spreadsheet_id = spreadsheet_id
        self.worksheet = worksheet or "Casos"
        self.retries = retries
        self.retry_seconds = retry_seconds
        self._lock = threading.RLock()
        self._retry_errors = (OSError,)
        if api is None:
            from google.oauth2.service_account import Credentials
            from googleapiclient.discovery import build
            from googleapiclient.errors import HttpError

            if not service_account_file:
                raise ValueError("GOOGLE_SERVICE_ACCOUNT_FILE es obligatorio")
            credentials = Credentials.from_service_account_file(
                str(service_account_file), scopes=SCOPES
            )
            api = build("sheets", "v4", credentials=credentials, cache_discovery=False)
            self._retry_errors = (HttpError, OSError)
        self.api = api
        self.ensure()

    @property
    def _range_prefix(self) -> str:
        return "'" + self.worksheet.replace("'", "''") + "'"

    def _execute(self, request):
        for attempt in range(self.retries):
            try:
                return request.execute()
            except self._retry_errors:
                if attempt + 1 == self.retries:
                    logger.error("Google Sheets no respondió tras %s intentos", self.retries)
                    raise
                logger.warning("Google Sheets no disponible; reintento %s/%s", attempt + 1, self.retries)
                time.sleep(self.retry_seconds)

    def ensure(self) -> None:
        with self._lock:
            metadata = self._execute(self.api.spreadsheets().get(
                spreadsheetId=self.spreadsheet_id,
                fields="sheets.properties(title)",
            ))
            titles = [sheet["properties"]["title"] for sheet in metadata.get("sheets", [])]
            if self.worksheet not in titles:
                self._execute(self.api.spreadsheets().batchUpdate(
                    spreadsheetId=self.spreadsheet_id,
                    body={"requests": [{"addSheet": {"properties": {"title": self.worksheet}}}]},
                ))
            response = self._execute(self.api.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id,
                range=f"{self._range_prefix}!A1:K1",
            ))
            values = response.get("values", [])
            if not values or not any(values[0]):
                self._execute(self.api.spreadsheets().values().update(
                    spreadsheetId=self.spreadsheet_id,
                    range=f"{self._range_prefix}!A1:K1",
                    valueInputOption="RAW", body={"values": [HEADERS]},
                ))
            elif values[0] != HEADERS:
                raise ValueError("Los encabezados de la pestaña no coinciden con la estructura requerida")

    def list(self) -> list[dict]:
        with self._lock:
            return [case for _, case in self._read_rows()]

    def _read_rows(self) -> list[tuple[int, dict]]:
        response = self._execute(self.api.spreadsheets().values().get(
            spreadsheetId=self.spreadsheet_id,
            range=f"{self._range_prefix}!A2:K",
        ))
        result = []
        for row_number, row in enumerate(response.get("values", []), start=2):
            padded = list(row) + [None] * (len(HEADERS) - len(row))
            if padded[0]:
                result.append((row_number, self._deserialize(tuple(padded[:len(HEADERS)]))))
        return result

    def transaction(self, operation: Callable[[list[dict]], T]) -> T:
        """Serialize a read-modify-write cycle within this application process."""
        with self._lock:
            numbered = self._read_rows()
            rows = [case for _, case in numbered]
            original_numbers = {case["Caso"]: number for number, case in numbered}
            result = operation(rows)
            identifiers = [str(case.get("Caso", "")) for case in rows]
            if not all(identifiers) or len(identifiers) != len(set(identifiers)):
                raise ValueError("Los identificadores de caso deben existir y ser únicos")

            updates = []
            additions = []
            for case in rows:
                values = self._serialize(case)
                row_number = original_numbers.get(case["Caso"])
                if row_number is None:
                    additions.append(values)
                else:
                    updates.append({
                        "range": f"{self._range_prefix}!A{row_number}:K{row_number}",
                        "values": [values],
                    })
            if updates:
                self._execute(self.api.spreadsheets().values().batchUpdate(
                    spreadsheetId=self.spreadsheet_id,
                    body={"valueInputOption": "RAW", "data": updates},
                ))
            if additions:
                self._execute(self.api.spreadsheets().values().append(
                    spreadsheetId=self.spreadsheet_id,
                    range=f"{self._range_prefix}!A:K",
                    valueInputOption="RAW", insertDataOption="INSERT_ROWS",
                    body={"values": additions},
                ))
            return result

    def save_case(self, case: dict) -> None:
        def update(rows: list[dict]) -> None:
            for index, current in enumerate(rows):
                if current["Caso"] == case["Caso"]:
                    rows[index] = case
                    return
            rows.append(case)
        self.transaction(update)

    def clear(self) -> None:
        """Delete case rows without deleting the worksheet or its headers."""
        with self._lock:
            self._execute(self.api.spreadsheets().values().clear(
                spreadsheetId=self.spreadsheet_id,
                range=f"{self._range_prefix}!A2:K",
                body={},
            ))

    @staticmethod
    def _serialize(case: dict) -> list:
        values = [case.get(header) for header in HEADERS[:-1]]
        values.append(json.dumps(case.get("_technical", {}), ensure_ascii=False))
        return values

    @staticmethod
    def _deserialize(row: tuple) -> dict:
        data = dict(zip(HEADERS, row))
        raw = data.pop("Datos técnicos") or "{}"
        try:
            data["_technical"] = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            data["_technical"] = {
                "corrupt_value": str(raw), "ai_last_error": "Datos técnicos dañados",
            }
            data["Acción pendiente"] = "Datos técnicos dañados. Revisar manualmente."
        return data

