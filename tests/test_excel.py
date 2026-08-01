from openpyxl import load_workbook


def test_excel_has_one_sheet_ten_visible_and_one_hidden(env):
    _, excel, _, _ = env
    workbook = load_workbook(excel.path)
    try:
        assert workbook.sheetnames == ["Casos"]
        sheet = workbook["Casos"]
        assert sheet.max_column == 11
        assert sum(not sheet.column_dimensions[column].hidden for column in "ABCDEFGHIJK") == 10
        assert sheet.column_dimensions["K"].hidden
    finally:
        workbook.close()


def test_excel_workbooks_are_closed_after_operations(env, monkeypatch):
    _, excel, _, cases = env
    original = __import__("app.services.excel_service", fromlist=["load_workbook"]).load_workbook
    opened = []

    def tracked(*args, **kwargs):
        workbook = original(*args, **kwargs)
        opened.append(workbook)
        return workbook

    monkeypatch.setattr("app.services.excel_service.load_workbook", tracked)
    cases.inbound("59170000001", "hola", "one")
    excel.list()
    assert opened
    assert all(workbook._archive is None for workbook in opened)
