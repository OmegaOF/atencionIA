from concurrent.futures import ThreadPoolExecutor

from app.services.case_service import IMAGE_PENDING
from app.services.date_service import normalize_timestamp


def test_known_unknown_and_normalization(env):
    _, storage, _, cases = env
    known, _, _ = cases.inbound("+591 7000-0001", "hola", "1")
    unknown, _, _ = cases.inbound("777-12345", "hola", "2")
    assert known["Contacto"] == "Cliente conocido de prueba"
    assert unknown["Contacto"] == "Posible cliente nuevo"
    assert unknown["Teléfono"] == "77712345"
    assert len(storage.list()) == 2


def test_parts_duplicate_close_and_new_case(env):
    _, storage, _, cases = env
    cases.inbound("59170000001", "a", "1")
    cases.inbound("59170000001", "b", "2")
    cases.inbound("59170000001", "b", "2")
    assert len(storage.list()) == 1
    assert len(storage.list()[0]["_technical"]["messages"]) == 2
    cases.close("CASO-000001")
    cases.inbound("59170000001", "nuevo", "3")
    assert [item["Caso"] for item in storage.list()] == ["CASO-000001", "CASO-000002"]


def test_image_priority_survives_later_text(env):
    _, _, _, cases = env
    case, _, _ = cases.inbound("77712345", media_id="media", message_id="i")
    assert case["Acción pendiente"] == IMAGE_PENDING
    case, _, _ = cases.inbound("77712345", text="más datos", message_id="t")
    assert case["Acción pendiente"] == IMAGE_PENDING


def test_meta_unix_timestamp_is_lapaz_iso():
    value = normalize_timestamp("1710000000", "America/La_Paz")
    assert value == "2024-03-09T12:00:00-04:00"


def test_invalid_timestamp_falls_back_to_aware_iso(caplog):
    value = normalize_timestamp("not-a-date", "America/La_Paz")
    assert value.endswith("-04:00")
    assert "Timestamp inválido" in caplog.text


def test_concurrent_different_numbers_get_different_ids(env):
    _, storage, _, cases = env
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda args: cases.inbound(*args), [
            ("59171111111", "uno", "a"), ("59172222222", "dos", "b")
        ]))
    rows = storage.list()
    assert len(rows) == 2
    assert len({row["Caso"] for row in rows}) == 2


def test_concurrent_same_number_keeps_every_message(env):
    _, storage, _, cases = env
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda index: cases.inbound(
            "59170000001", f"mensaje {index}", f"id-{index}"
        ), range(8)))
    rows = storage.list()
    assert len(rows) == 1
    assert len(rows[0]["_technical"]["messages"]) == 8
    assert len(set(rows[0]["_technical"]["processed_message_ids"])) == 8


def test_concurrent_message_and_close_never_loses_message(env):
    _, storage, _, cases = env
    case, _, _ = cases.inbound("59170000001", "inicial", "initial")
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(cases.inbound, "59170000001", "durante cierre", "race-message"),
            pool.submit(cases.close, case["Caso"]),
        ]
        for future in futures:
            future.result()
    messages = [
        message["message_id"]
        for row in storage.list()
        for message in row["_technical"]["messages"]
    ]
    assert "initial" in messages
    assert "race-message" in messages
