from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    timezone: str = "America/La_Paz"
    storage_provider: Literal["google_sheets"] = "google_sheets"
    google_sheets_id: str = ""
    google_sheets_worksheet: str = "Casos"
    google_service_account_file: Path = Path("secrets/google-service-account.json")
    known_contacts_path: Path = Path("data/contactos_conocidos.json")
    pending_events_path: Path = Path("data/eventos_pendientes.jsonl")
    media_dir: Path = Path("data/media")
    log_path: Path = Path("logs/app.log")
    ack_delay_minutes: int = 10
    reminder_check_seconds: int = 30
    ai_provider: str = "ollama"
    ai_debounce_seconds: float = 45
    ai_max_conversation_chars: int = 12000
    ai_max_summary_chars: int = 800
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2:1b"
    ollama_timeout_seconds: int = 90
    ollama_keep_alive: str = "5m"
    meta_send_mode: Literal["mock", "real"] = "mock"
    meta_verify_token: str = ""
    meta_access_token: str = ""
    meta_phone_number_id: str = ""
    meta_app_secret: str = ""
    meta_graph_api_version: str = ""
    public_base_url: str = ""
    meta_validate_signature: bool = False
    max_message_chars: int = 5000
    google_sheets_retries: int = 3
    google_sheets_retry_seconds: float = 1
    log_level: str = "INFO"


settings = Settings()
