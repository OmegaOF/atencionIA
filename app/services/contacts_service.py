import csv
import io
import json
import logging
import re
import shutil
from datetime import datetime
from pathlib import Path

from filelock import FileLock

logger = logging.getLogger(__name__)


class ContactsCorruptError(RuntimeError):
    pass


def normalize_phone(value: str) -> str:
    return "".join(re.findall(r"\d", value or ""))


class ContactsService:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.corrupt = False
        self.corrupt_backup: Path | None = None
        self._ensure()

    def _ensure(self) -> None:
        if not self.path.exists():
            self._write({
                "59170000001": "Cliente conocido de prueba",
                "59170000002": "María Pérez",
            })

    def _read_unlocked(self) -> dict[str, str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("La raíz no es un objeto")
            self.corrupt = False
            return {str(k): str(v) for k, v in data.items()}
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            self.corrupt = True
            if self.path.exists() and self.corrupt_backup is None:
                suffix = datetime.now().strftime("%Y%m%d_%H%M%S")
                self.corrupt_backup = self.path.with_name(
                    f"{self.path.stem}.corrupto_{suffix}{self.path.suffix}"
                )
                shutil.copy2(self.path, self.corrupt_backup)
            logger.critical("Archivo de contactos dañado; automatismos bloqueados: %s", exc)
            raise ContactsCorruptError("El archivo de contactos está dañado") from exc

    def all(self) -> dict[str, str]:
        with FileLock(str(self.path) + ".lock"):
            return self._read_unlocked()

    def status(self) -> dict[str, object]:
        try:
            count = len(self.all())
            return {"healthy": True, "count": count, "message": None}
        except ContactsCorruptError:
            return {
                "healthy": False,
                "count": 0,
                "message": "Contactos dañados. Corrija o restaure el archivo; automatismos bloqueados.",
                "backup": str(self.corrupt_backup) if self.corrupt_backup else None,
            }

    def _write(self, data: dict[str, str]) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def save(self, data: dict[str, str]) -> None:
        with FileLock(str(self.path) + ".lock"):
            self._read_unlocked()
            self._write(data)

    def add(self, phone: str, name: str) -> str:
        normalized = normalize_phone(phone)
        if not normalized or not name.strip():
            raise ValueError("Número y nombre obligatorios")
        data = self.all()
        data[normalized] = name.strip()
        self.save(data)
        return normalized

    def preview_csv(self, text: str) -> list[dict[str, object]]:
        return self._preview_rows(
            ((row.get("telefono") or row.get("phone") or "",
              row.get("nombre") or row.get("name") or "")
             for row in csv.DictReader(io.StringIO(text)))
        )

    def preview_vcf(self, text: str) -> list[dict[str, object]]:
        pairs: list[tuple[str, str]] = []
        for card in re.split(r"END:VCARD", text, flags=re.IGNORECASE):
            name = re.search(r"^FN[^:]*:(.+)$", card, re.MULTILINE | re.IGNORECASE)
            if name:
                pairs.extend(
                    (phone, name.group(1).strip())
                    for phone in re.findall(r"^TEL[^:]*:(.+)$", card, re.MULTILINE | re.IGNORECASE)
                )
        return self._preview_rows(pairs)

    def _preview_rows(self, pairs: object) -> list[dict[str, object]]:
        known = self.all()
        result = []
        seen: set[str] = set()
        for raw_phone, raw_name in pairs:
            phone = normalize_phone(raw_phone)
            name = raw_name.strip()
            if phone and name:
                duplicate = phone in known or phone in seen
                result.append({"phone": phone, "name": name, "duplicate": duplicate})
                seen.add(phone)
        return result

    def import_rows(self, rows: list[dict[str, object]]) -> int:
        data = self.all()
        added = 0
        for row in rows:
            phone = normalize_phone(str(row.get("phone", "")))
            name = str(row.get("name", "")).strip()
            if phone and name and phone not in data:
                data[phone] = name
                added += 1
        self.save(data)
        return added
