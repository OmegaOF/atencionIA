import copy

import pytest

from app.services.google_sheets_service import GoogleSheetsService, HEADERS


class Request:
    def __init__(self, action):
        self.action = action

    def execute(self):
        return self.action()


class ValuesResource:
    def __init__(self, api):
        self.api = api

    def get(self, **kwargs):
        cell_range = kwargs["range"]
        return Request(lambda: {"values": copy.deepcopy(
            [self.api.rows[0]] if "A1:K1" in cell_range and self.api.rows else
            self.api.rows[1:] if "A2:K" in cell_range else []
        )})

    def update(self, **kwargs):
        def action():
            values = copy.deepcopy(kwargs["body"]["values"])
            if "A1:K1" in kwargs["range"]:
                if self.api.rows:
                    self.api.rows[0] = values[0]
                else:
                    self.api.rows.extend(values)
            return {}
        return Request(action)

    def batchUpdate(self, **kwargs):
        def action():
            for item in kwargs["body"]["data"]:
                number = int(item["range"].split("!A")[1].split(":")[0])
                self.api.rows[number - 1] = copy.deepcopy(item["values"][0])
            return {}
        return Request(action)

    def append(self, **kwargs):
        return Request(lambda: self.api.rows.extend(copy.deepcopy(kwargs["body"]["values"])) or {})

    def clear(self, **kwargs):
        return Request(lambda: self.api.rows.__setitem__(slice(1, None), []) or {})


class SpreadsheetsResource:
    def __init__(self, api):
        self.api = api
        self._values = ValuesResource(api)

    def get(self, **kwargs):
        return Request(lambda: {"sheets": [
            {"properties": {"title": title}} for title in self.api.sheets
        ]})

    def batchUpdate(self, **kwargs):
        def action():
            title = kwargs["body"]["requests"][0]["addSheet"]["properties"]["title"]
            self.api.sheets.append(title)
            return {}
        return Request(action)

    def values(self):
        return self._values


class FakeSheetsApi:
    def __init__(self, sheets=None, rows=None):
        self.sheets = sheets or ["Hoja 1"]
        self.rows = rows or []
        self._spreadsheets = SpreadsheetsResource(self)

    def spreadsheets(self):
        return self._spreadsheets


def sample(case_id="CASO-000001", summary="Pendiente"):
    return dict(zip(HEADERS[:-1], [
        case_id, "59170000001", "Ana", "2026-01-01", "2026-01-01",
        "Por atender", "Consulta", "Normal", summary, "Responder",
    ])) | {"_technical": {"processed_message_ids": ["one"]}}


def test_creates_worksheet_and_headers_when_empty():
    api = FakeSheetsApi()
    service = GoogleSheetsService("spreadsheet-id", "Casos", api=api)
    assert "Casos" in api.sheets
    assert api.rows == [HEADERS]
    assert service.list() == []


def test_appends_then_updates_the_same_physical_row():
    api = FakeSheetsApi(sheets=["Casos"], rows=[HEADERS.copy()])
    service = GoogleSheetsService("spreadsheet-id", "Casos", api=api)
    service.save_case(sample())
    assert len(api.rows) == 2
    changed = sample(summary="Actualizado")
    service.save_case(changed)
    assert len(api.rows) == 2
    assert service.list()[0]["Resumen"] == "Actualizado"
    assert service.list()[0]["_technical"]["processed_message_ids"] == ["one"]


def test_rejects_duplicate_case_identifiers():
    api = FakeSheetsApi(sheets=["Casos"], rows=[HEADERS.copy()])
    service = GoogleSheetsService("spreadsheet-id", "Casos", api=api)
    with pytest.raises(ValueError, match="únicos"):
        service.transaction(lambda rows: rows.extend([sample(), sample()]))
    assert len(api.rows) == 1


def test_clear_preserves_headers():
    api = FakeSheetsApi(sheets=["Casos"], rows=[HEADERS.copy()])
    service = GoogleSheetsService("spreadsheet-id", "Casos", api=api)
    service.save_case(sample())
    service.clear()
    assert api.rows == [HEADERS]
