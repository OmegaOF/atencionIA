import hashlib
import hmac
import importlib

from fastapi.testclient import TestClient


META_PAYLOAD = {
    "entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": "59170000001", "profile": {"name": "Perfil"}}],
        "messages": [{"from": "59170000001", "id": "wamid-one", "timestamp": "1710000000",
                      "type": "text", "text": {"body": "Necesito una consulta"}}],
    }}]}]
}


def load_app(tmp_path, monkeypatch, environment="development", signature=False, ai_provider="disabled"):
    from tests.conftest import FakeSheetsStorage
    values = {
        "APP_ENV": environment, "GOOGLE_SHEETS_ID": "sheet-for-tests",
        "KNOWN_CONTACTS_PATH": str(tmp_path / "contacts.json"),
        "PENDING_EVENTS_PATH": str(tmp_path / "events.jsonl"),
        "LOG_PATH": str(tmp_path / "app.log"),
        "META_VERIFY_TOKEN": "verify", "META_APP_SECRET": "secret",
        "META_VALIDATE_SIGNATURE": "true" if signature else "false",
        "AI_PROVIDER": ai_provider, "AI_DEBOUNCE_SECONDS": "1",
        "META_SEND_MODE": "mock",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    import app.config
    app.config.settings = app.config.Settings()
    import app.services.google_sheets_service
    monkeypatch.setattr(
        app.services.google_sheets_service, "GoogleSheetsService", FakeSheetsStorage
    )
    import app.main
    return importlib.reload(app.main)


def test_panel_contacts_and_import_endpoints(tmp_path, monkeypatch):
    module = load_app(tmp_path, monkeypatch)
    with TestClient(module.app) as client:
        html = client.get("/").text
        assert "Contactos conocidos" in html
        assert "Última actividad" in html
        assert client.get("/api/contacts").status_code == 200
        assert client.post("/api/contacts", json={"phone": "59173333333", "name": "Rosa"}).status_code == 200
        preview = client.post(
            "/api/contacts/import/csv/preview",
            files={"file": ("contacts.csv", b"nombre,telefono\nLuis,59174444444\n")},
        )
        assert preview.status_code == 200
        assert client.post("/api/contacts/import/confirm", json=preview.json()).json()["added"] == 1


def test_webhook_real_flow_schedules_ai_and_converts_timestamp(tmp_path, monkeypatch):
    module = load_app(tmp_path, monkeypatch, ai_provider="ollama")
    scheduled = []
    monkeypatch.setattr(module.ai_manager, "schedule", lambda case_id, version: scheduled.append((case_id, version)))
    with TestClient(module.app) as client:
        assert client.post("/webhook", json=META_PAYLOAD).status_code == 200
        client.portal.call(module.event_queue.join)
        rows = client.get("/api/cases").json()
        assert len(rows) == 1
        assert rows[0]["Apertura"] == "2024-03-09T12:00:00-04:00"
        assert scheduled == [("CASO-000001", 1)]



def test_disabled_ai_does_not_schedule_debounce(tmp_path, monkeypatch):
    module = load_app(tmp_path, monkeypatch, ai_provider="disabled")
    scheduled = []
    monkeypatch.setattr(
        module.ai_manager, "schedule",
        lambda case_id, version: scheduled.append((case_id, version)),
    )
    with TestClient(module.app) as client:
        response = client.post(
            "/dev/mock-message",
            json={"phone": "59170000001", "text": "hola"},
        )
        assert response.status_code == 200
        assert response.json()["Resumen"] == "Pendiente de análisis IA"
        assert scheduled == []
        assert client.post(
            "/api/cases/CASO-000001/reanalyze"
        ).status_code == 409

def test_valid_and_invalid_meta_signatures(tmp_path, monkeypatch):
    module = load_app(tmp_path, monkeypatch, signature=True)
    import json
    body = json.dumps(META_PAYLOAD).encode()
    valid = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()
    with TestClient(module.app) as client:
        assert client.post("/webhook", content=body, headers={"X-Hub-Signature-256": valid, "Content-Type": "application/json"}).status_code == 200
        assert client.post("/webhook", content=body, headers={"X-Hub-Signature-256": "sha256=bad", "Content-Type": "application/json"}).status_code == 403


def test_pending_events_recovered_sequentially(tmp_path, monkeypatch):
    module = load_app(tmp_path, monkeypatch)
    module.events.enqueue(META_PAYLOAD)
    with TestClient(module.app) as client:
        client.portal.call(module.event_queue.join)
        assert len(client.get("/api/cases").json()) == 1
        assert module.events.records()[0]["status"] == "processed"


def test_dev_endpoints_absent_in_production(tmp_path, monkeypatch):
    module = load_app(tmp_path, monkeypatch, environment="production")
    with TestClient(module.app) as client:
        assert client.post("/dev/mock-message", json={"phone": "1", "text": "x"}).status_code == 404


def test_local_known_unknown_image_parts_close_and_new_case(tmp_path, monkeypatch):
    module = load_app(tmp_path, monkeypatch)
    async def fake_send(phone, text):
        return "mock-message-outbound"
    monkeypatch.setattr(module.whatsapp, "send_text", fake_send)
    with TestClient(module.app) as client:
        assert client.post("/dev/mock-message", json={"phone": "59170000001", "text": "hola"}).status_code == 200
        unknown = client.post("/dev/mock-message", json={"phone": "77711111", "text": "parte 1"}).json()
        assert unknown["_technical"]["carnet_requested"]
        assert unknown["Acción pendiente"] == "Número no reconocido. Se solicitó fotografía del carnet."
        assert unknown["_technical"]["messages"][-1]["message_id"].startswith("mock-message-")
        client.post("/dev/mock-message", json={"phone": "77711111", "text": "parte 2"})
        image = client.post("/dev/mock-image", json={"phone": "77711111", "media_id": "img"}).json()
        assert image["Acción pendiente"].startswith("Imagen recibida")
        case_id = unknown["Caso"]
        assert client.post(f"/api/cases/{case_id}/close").status_code == 200
        newer = client.post("/dev/mock-message", json={"phone": "77711111", "text": "nuevo"}).json()
        assert newer["Caso"] != case_id
        rows = client.get("/api/cases").json()
        assert len(rows) == 3
