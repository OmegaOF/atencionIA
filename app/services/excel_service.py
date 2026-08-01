from __future__ import annotations
import json
import logging
import os
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, TypeVar

from filelock import FileLock, Timeout
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
logger = logging.getLogger(__name__)
T = TypeVar("T")
HEADERS = [
    "Caso", "Teléfono", "Contacto", "Apertura", "Última actividad", "Estado",
    "Clasificación", "Urgencia", "Resumen", "Acción pendiente", "Datos técnicos",
]


class ExcelService:
    def __init__(self, path: Path, backup_dir: Path, retries: int = 10,
                 retry_seconds: float = 3, retention: int = 10):
        self.path = Path(path)
        self.backup_dir = Path(backup_dir)
        self.retries = retries
        self.retry_seconds = retry_seconds
        self.retention = retention
        self.lock = FileLock(str(self.path) + ".lock")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.ensure()

    def ensure(self) -> None:
        with self.lock:
            if self.path.exists():
                workbook = load_workbook(self.path)
                try:
                    if workbook.sheetnames != ["Casos"]:
                        raise ValueError("El Excel debe contener únicamente la hoja Casos")
                finally:
                    workbook.close()
                return
            workbook = Workbook()
            try:
                sheet = workbook.active
                sheet.title = "Casos"
                sheet.append(HEADERS)
                sheet.freeze_panes = "A2"
                sheet.auto_filter.ref = "A1:K1"
                sheet.column_dimensions["K"].hidden = True
                for cell in sheet[1]:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="24527A")
                    cell.alignment = Alignment(horizontal="center")
                for index, width in enumerate([16, 16, 26, 20, 20, 15, 32, 14, 55, 48, 12], 1):
                    sheet.column_dimensions[chr(64 + index)].width = width
                for formula, column in [
                    ('"Por atender,Atendido"', "F"),
                    ('"Normal,Importante,Urgente"', "H"),
                ]:
                    validation = DataValidation(type="list", formula1=formula)
                    sheet.add_data_validation(validation)
                    validation.add(f"{column}2:{column}1048576")
                workbook.save(self.path)
                logger.info("Excel creado")
            finally:
                workbook.close()

    def list(self) -> list[dict]:
        with self.lock:
            workbook = load_workbook(self.path)
            try:
                sheet = workbook["Casos"]
                return [
                    self._deserialize(row)
                    for row in sheet.iter_rows(min_row=2, values_only=True)
                    if row[0]
                ]
            finally:
                workbook.close()

    def transaction(self, operation: Callable[[list[dict]], T]) -> T:
        """Run a full read-modify-write operation under one cross-process lock."""
        for attempt in range(self.retries):
            try:
                with self.lock.acquire(timeout=1):
                    workbook = load_workbook(self.path)
                    try:
                        sheet = workbook["Casos"]
                        rows = [
                            self._deserialize(row)
                            for row in sheet.iter_rows(min_row=2, values_only=True)
                            if row[0]
                        ]
                        result = operation(rows)
                        self._replace_rows(sheet, rows)
                        temporary = self._save_temporary(workbook)
                    finally:
                        workbook.close()
                    self._replace_from_temporary(temporary)
                    return result
            except (PermissionError, OSError, Timeout) as exc:
                logger.warning("Excel bloqueado; reintento %s/%s: %s", attempt + 1, self.retries, exc)
                if attempt + 1 == self.retries:
                    logger.exception("Fallo definitivo de Excel")
                    raise
                time.sleep(self.retry_seconds)
        raise RuntimeError("No se pudo completar la transacción")

    def save_case(self, case: dict) -> None:
        def update(rows: list[dict]) -> None:
            for index, current in enumerate(rows):
                if current["Caso"] == case["Caso"]:
                    rows[index] = case
                    return
            rows.append(case)
        self.transaction(update)

    def _replace_rows(self, sheet, rows: list[dict]) -> None:
        if sheet.max_row > 1:
            sheet.delete_rows(2, sheet.max_row - 1)
        for case in rows:
            values = [case.get(header) for header in HEADERS[:-1]]
            values.append(json.dumps(case["_technical"], ensure_ascii=False))
            sheet.append(values)
            for cell in sheet[sheet.max_row]:
                cell.alignment = Alignment(wrap_text=True, vertical="top")

    def _save_temporary(self, workbook) -> Path:
        """Save while open; replacement happens only after the source handle closes."""
        if self.path.exists():
            backup = self.backup_dir / f"casos_{datetime.now():%Y%m%d_%H%M%S_%f}.xlsx"
            shutil.copy2(self.path, backup)
            logger.info("Backup creado: %s", backup.name)
        temporary = self.path.with_suffix(".tmp.xlsx")
        workbook.save(temporary)
        return temporary

    def _replace_from_temporary(self, temporary: Path) -> None:
        verification = load_workbook(temporary, read_only=True)
        try:
            if verification.sheetnames != ["Casos"]:
                raise ValueError("Guardado temporal inválido")
        finally:
            verification.close()
        os.replace(temporary, self.path)
        for old in sorted(self.backup_dir.glob("*.xlsx"), reverse=True)[self.retention:]:
            old.unlink(missing_ok=True)

    @staticmethod
    def _deserialize(row: tuple) -> dict:
        data = dict(zip(HEADERS, row))
        raw = data.pop("Datos técnicos") or "{}"
        try:
            data["_technical"] = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            data["_technical"] = {
                "corrupt_value": str(raw),
                "ai_last_error": "Datos técnicos dañados",
            }
            data["Acción pendiente"] = "Datos técnicos dañados. Revisar manualmente."
        return data
