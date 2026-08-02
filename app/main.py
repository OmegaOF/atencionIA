import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.logging_config import configure
from app.models import HumanResponse, MockImage, MockMessage
from app.services.ai_analysis_service import AIAnalysisService, DebouncedAIManager
from app.services.automatic_messages_service import AutomaticMessages
from app.services.case_service import CaseService
from app.services.contacts_service import ContactsCorruptError, ContactsService
from app.services.google_sheets_service import GoogleSheetsService
from app.services.ollama_service import OllamaService
from app.services.pending_events_service import PendingEvents
from app.services.scheduler_service import Scheduler
from app.services.whatsapp_service import WhatsAppService

configure(settings.log_path, settings.log_level)
logger = logging.getLogger(__name__)
storage = GoogleSheetsService(
    settings.google_sheets_id, settings.google_sheets_worksheet,
    settings.google_service_account_file, settings.google_sheets_retries,
    settings.google_sheets_retry_seconds,
)
contacts = ContactsService(settings.known_contacts_path)
cases = CaseService(storage, contacts, settings)
whatsapp = WhatsAppService(settings)
events = PendingEvents(settings.pending_events_path)
automatic = AutomaticMessages(settings, cases, whatsapp)
analyzer = AIAnalysisService(settings, OllamaService(settings))
ai_manager = DebouncedAIManager(settings, cases, analyzer)
scheduler = Scheduler(settings.reminder_check_seconds, automatic.check)
event_queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()
event_worker_task: asyncio.Task | None = None


async def handle_inbound(phone: str, *, text: str | None = None,
                         message_id: str | None = None, profile_name: str | None = None,
                         media_id: str | None = None, timestamp: object = None,
                         source: str = "mock") -> dict:
    """The one shared post-persistence flow for real and simulated messages."""
    case, created, duplicate = cases.inbound(
        phone, text, message_id, profile_name, media_id, timestamp, source
    )
    if duplicate:
        return case
    if created and not case["_technical"].get("recognized_contact") and not media_id:
        await automatic.request_carnet(case["Caso"])
        case = cases.get(case["Caso"])
    if text is not None and settings.ai_provider != "disabled":
        ai_manager.schedule(case["Caso"], case["_technical"]["ai_debounce_version"])
    return case


async def process_payload(payload: dict) -> None:
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            profiles = {
                contact.get("wa_id"): contact.get("profile", {}).get("name")
                for contact in value.get("contacts", [])
            }
            for message in value.get("messages", []):
                common = {
                    "phone": message.get("from", ""), "message_id": message.get("id"),
                    "profile_name": profiles.get(message.get("from")),
                    "timestamp": message.get("timestamp"), "source": "whatsapp",
                }
                if message.get("type") == "text":
                    await handle_inbound(
                        **common, text=message.get("text", {}).get("body", "")
                    )
                elif message.get("type") == "image":
                    await handle_inbound(
                        **common, media_id=message.get("image", {}).get("id")
                    )


async def event_worker() -> None:
    while True:
        event_id, payload = await event_queue.get()
        try:
            await process_payload(payload)
            events.mark(event_id, "processed")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Fallo al procesar evento %s", event_id)
            events.mark(event_id, "pending", str(exc))
        finally:
            event_queue.task_done()


@asynccontextmanager
async def lifespan(_: FastAPI):
    global event_worker_task
    event_worker_task = asyncio.create_task(event_worker())
    for event in events.records():
        if event.get("status") == "pending":
            logger.info("Evento recuperado: %s", event["event_id"])
            await event_queue.put((event["event_id"], event["payload"]))
    automatic.release_stale_claims()
    if settings.ai_provider != "disabled":
        ai_manager.recover()
    scheduler.start()
    yield
    await scheduler.stop()
    await ai_manager.stop()
    if event_worker_task:
        event_worker_task.cancel()
        await asyncio.gather(event_worker_task, return_exceptions=True)
    events.compact()


app = FastAPI(title="Asistente local WhatsApp", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/")
def index():
    return FileResponse("app/static/index.html")


@app.get("/webhook")
def verify(request: Request):
    query = request.query_params
    if (query.get("hub.mode") == "subscribe"
            and query.get("hub.verify_token") == settings.meta_verify_token):
        return PlainTextResponse(query.get("hub.challenge", ""))
    raise HTTPException(403, "Verificación rechazada")


@app.post("/webhook")
async def webhook(request: Request):
    body = await request.body()
    if not whatsapp.validate_signature(body, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(403, "Firma inválida")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise HTTPException(400, "JSON inválido") from exc
    event_id = events.enqueue(payload)
    await event_queue.put((event_id, payload))
    return {"status": "accepted"}


@app.get("/api/status")
def status():
    return {
        "contacts": contacts.status(),
        "ai_provider": settings.ai_provider,
        "meta_send_mode": settings.meta_send_mode,
    }


@app.get("/api/cases")
def list_cases():
    return storage.list()


@app.get("/api/cases/{case_id}")
def get_case(case_id: str):
    case = cases.get(case_id)
    if not case:
        raise HTTPException(404, "Caso inexistente")
    return case


@app.post("/api/cases/{case_id}/responded")
def responded(case_id: str):
    return cases.human(case_id)


@app.post("/api/cases/{case_id}/close")
def close(case_id: str):
    return cases.close(case_id)


@app.patch("/api/cases/{case_id}")
async def edit(case_id: str, request: Request):
    changes = await request.json()
    allowed = {key: value for key, value in changes.items()
               if key in ("Resumen", "Acción pendiente")}
    try:
        return cases.edit_fields(
            case_id, allowed, manual_summary="Resumen" in allowed
        )
    except KeyError as exc:
        raise HTTPException(404, "Caso inexistente") from exc


@app.post("/api/cases/{case_id}/send")
async def send(case_id: str, request: Request):
    text = (await request.json()).get("text", "").strip()
    if not text or len(text) > settings.max_message_chars:
        raise HTTPException(422, "Mensaje vacío o demasiado largo")
    case = cases.get(case_id)
    if not case:
        raise HTTPException(404, "Caso inexistente")
    try:
        message_id = await whatsapp.send_text(case["Teléfono"], text)
    except Exception as exc:
        logger.error("Error de Meta al enviar mensaje manual: %s", exc)
        raise HTTPException(502, str(exc)) from exc
    return cases.human(case_id, text, message_id)


@app.post("/api/cases/{case_id}/reanalyze")
async def reanalyze(case_id: str):
    if settings.ai_provider == "disabled":
        raise HTTPException(409, "IA deshabilitada")
    case = cases.get(case_id)
    if not case:
        raise HTTPException(404, "Caso inexistente")
    ai_manager.schedule(case_id, case["_technical"]["ai_debounce_version"])
    return {"status": "queued"}


@app.post("/api/cases/{case_id}/retry-carnet")
async def retry_carnet(case_id: str):
    if not cases.get(case_id):
        raise HTTPException(404, "Caso inexistente")
    success = await automatic.request_carnet(case_id)
    return {"sent": success, "case": cases.get(case_id)}


@app.post("/api/cases/{case_id}/confirm")
async def confirm(case_id: str, request: Request):
    return cases.confirm(case_id, (await request.json()).get("name", ""))


@app.get("/api/contacts")
def contact_list(q: str = ""):
    try:
        return [{"phone": phone, "name": name} for phone, name in contacts.all().items()
                if q.lower() in f"{phone} {name}".lower()]
    except ContactsCorruptError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.post("/api/contacts")
async def add_contact(request: Request):
    data = await request.json()
    phone = contacts.add(data.get("phone", ""), data.get("name", ""))
    return {"phone": phone, "name": data["name"]}


@app.put("/api/contacts/{phone}")
async def edit_contact(phone: str, request: Request):
    name = (await request.json()).get("name", "")
    normalized = contacts.add(phone, name)
    return {"phone": normalized, "name": name}


@app.post("/api/contacts/import/{kind}/preview")
async def preview(kind: str, file: UploadFile = File(...)):
    if kind not in {"csv", "vcf"}:
        raise HTTPException(404, "Formato no admitido")
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    return contacts.preview_csv(text) if kind == "csv" else contacts.preview_vcf(text)


@app.post("/api/contacts/import/confirm")
async def import_confirm(request: Request):
    rows = await request.json()
    return {"added": contacts.import_rows(rows),
            "duplicates": sum(bool(row.get("duplicate")) for row in rows)}


if settings.app_env == "development":
    @app.post("/dev/mock-message")
    async def mock_message(message: MockMessage):
        return await handle_inbound(
            message.phone, text=message.text, message_id=message.message_id,
            profile_name=message.name, timestamp=message.timestamp, source="mock",
        )

    @app.post("/dev/mock-image")
    async def mock_image(message: MockImage):
        return await handle_inbound(
            message.phone, message_id=message.message_id, profile_name=message.name,
            media_id=message.media_id or "mock-media", timestamp=message.timestamp,
            source="mock",
        )

    @app.post("/dev/mock-human-response")
    async def mock_human(message: HumanResponse):
        return cases.human(
            message.case_id, None if message.mark_only else message.text
        )

    @app.post("/dev/mock-reset")
    async def reset(request: Request):
        if (await request.json()).get("confirm") != "BORRAR DATOS DE PRUEBA":
            raise HTTPException(400, "Confirmación explícita requerida")
        storage.clear()
        return {"reset": True}
