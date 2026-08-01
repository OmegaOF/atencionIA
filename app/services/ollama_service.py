from typing import Any

import httpx


class OllamaService:
    def __init__(self, settings: Any):
        self.settings = settings

    async def generate(self, prompt: str) -> str:
        if not self.settings.ollama_base_url.startswith(
            ("http://127.0.0.1", "http://localhost")
        ):
            raise RuntimeError("Ollama debe usar localhost")
        payload = {
            "model": self.settings.ollama_model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "keep_alive": self.settings.ollama_keep_alive,
            "options": {"temperature": 0.1, "num_predict": 500},
        }
        async with httpx.AsyncClient(
            timeout=self.settings.ollama_timeout_seconds
        ) as client:
            response = await client.post(
                self.settings.ollama_base_url + "/api/generate", json=payload
            )
            response.raise_for_status()
            data = response.json()
        if not isinstance(data.get("response"), str):
            raise RuntimeError("Respuesta inválida de Ollama")
        return data["response"]
