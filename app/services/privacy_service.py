import re


def anonymize(messages: list[dict], name: str = "", limit: int = 12000) -> str:
    text = "\n".join(
        message.get("text", "")
        for message in messages
        if message.get("type") == "text"
    )
    if name:
        text = re.sub(re.escape(name), "CLIENTE", text, flags=re.IGNORECASE)
    text = re.sub(r"\+?\d[\d\s()-]{6,}\d", "[NÚMERO OCULTO]", text)
    text = re.sub(r"\b\d{7,}\b", "[IDENTIFICADOR OCULTO]", text)
    return text[-limit:]
