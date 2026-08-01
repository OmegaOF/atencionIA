from datetime import datetime


def greeting(now: datetime) -> str:
    if now.hour < 12:
        return "Buenos días"
    if now.hour < 19:
        return "Buenas tardes"
    return "Buenas noches"


def carnet_message(now: datetime) -> str:
    return (
        f"{greeting(now)}, profe. Para poder verificar sus datos y revisar su "
        "solicitud, por favor envíeme una fotografía clara de su carnet de "
        "identidad. Una vez recibida, consultaré su caso y le confirmaré."
    )


def acknowledgement(now: datetime) -> str:
    return f"{greeting(now)}, profe. Consultaré y le confirmaré."
