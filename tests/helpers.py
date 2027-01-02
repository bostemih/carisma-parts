from __future__ import annotations

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape


def _col_xml(ref: str, value: object, shared_index: dict[str, int], shared: list[str]) -> str:
    if isinstance(value, tuple) and value[0] == "s":
        text = str(value[1])
        if text not in shared_index:
            shared_index[text] = len(shared)
            shared.append(text)
        idx = shared_index[text]
        return f'<c r="{ref}" t="s"><v>{idx}</v></c>'
    text = escape(str(value))
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def write_test_xlsx(path: Path, sheets: dict[str, dict[int, dict[str, object]]]) -> None:
    shared: list[str] = []
    shared_index: dict[str, int] = {}
    sheet_xmls: dict[str, bytes] = {}

    for sheet_name, rows in sheets.items():
        row_parts = []
        for r_num in sorted(rows):
            cols = []
            for col in sorted(rows[r_num]):
                cols.append(_col_xml(f"{col}{r_num}", rows[r_num][col], shared_index, shared))
            row_parts.append(f'<row r="{r_num}">{"".join(cols)}</row>')
        xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(row_parts)}</sheetData></worksheet>'
        )
        sheet_xmls[sheet_name] = xml.encode("utf-8")

    names = list(sheets.keys())
    sheets_tag = "".join(
        f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}" />'
        for i, name in enumerate(names, start=1)
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{sheets_tag}</sheets></workbook>"
    )
    rels = "".join(
        f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml" />'
        for i in range(1, len(names) + 1)
    )
    if shared:
        rels += (
            f'<Relationship Id="rIdShared" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml" />'
        )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{rels}</Relationships>"
    )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", wb_xml.encode("utf-8"))
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml.encode("utf-8"))
        for i, name in enumerate(names, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", sheet_xmls[name])
        if shared:
            si_tags = "".join(f'<si><t xml:space="preserve">{escape(s)}</t></si>' for s in shared)
            sst = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                f'count="{len(shared)}" uniqueCount="{len(shared)}">{si_tags}</sst>'
            )
            zf.writestr("xl/sharedStrings.xml", sst.encode("utf-8"))


def sample_sheets() -> dict[str, dict[int, dict[str, object]]]:
    return {
        "Моя машина": {
            1: {"A": "Параметр", "B": "Значение"},
            2: {"A": "Модель", "B": "Mitsubishi Carisma"},
            3: {"A": "Дата выпуска", "B": "Декабрь 2001"},
            4: {"A": "Клубная версия", "B": "2 рестайлинг (restyle_2) — подтверждено OBD-II"},
            5: {"A": "Кузов", "B": "Хэтчбек"},
            6: {"A": "Двигатель", "B": "1.6 MPI, 4G92 (атмосферный бензиновый)"},
            7: {"A": "КПП штатная и фактическая", "B": "МКП F5MR1 = Renault JB3"},
            8: {"A": "Комплектация", "B": "Classic"},
            9: {"A": "Кондиционер / ГУР", "B": "Да / Да"},
        },
        "ТО и расходники": {
            1: {"A": "Позиция", "B": "OEM", "C": "Аналоги", "D": "Параметры", "E": "Применимость", "F": "Опыт"},
            2: {
                "A": "Масло моторное",
                "B": "—",
                "C": "Rosneft Magnum C3 5W-30; NGN 5W-30",
                "D": "3,8 л, A3/B4",
                "E": "Штатно 1.6 (4G92) атмосферный",
                "F": "Я лил оба варианта — нареканий нет",
            },
            3: {
                "A": "Фильтр масляный",
                "B": ("s", "MZ690150; MD365876"),
                "C": ("s", "MANN-FILTER — W 610/3; LYNXauto —SPE5517; INA — 530030230 (в сборе)"),
                "D": "14 Н·м",
                "E": "Штатно 1.6 MT",
                "F": "Ставил MANN — норм",
            },
            4: {
                "A": "Фильтр топливный тонкой очистки (под капотом, проходной)",
                "B": "MB957348; MR355667",
                "C": "AZUMI — FST1",
                "D": "Проходной",
                "E": "2 рест — не применяется",
                "F": "На моей 2 рест его нет",
            },
            5: {
                "A": "Масло в МКПП (жидкость)",
                "B": "MZ320901",
                "C": "Mitsubishi MZ320901 (оригинал; выпуск ОАЭ); Elf Tranself TRX 75W-80W",
                "D": "GL-4, 3,4 л",
                "E": "МКП F5MR1 (Renault JB3)",
                "F": "Менял в сервисе",
            },
            6: {
                "A": "Щётка задняя",
                "B": "MR910558",
                "C": "Bosch — 3397004760",
                "D": "500 мм",
                "E": "Хэтчбек",
                "F": "Штатная",
            },
            7: {
                "A": "Новая позиция участника",
                "B": "MR999999",
                "C": "Brand — X1",
                "D": "Тест",
                "E": "Предположительно на 1.6",
                "F": "Ещё не проверял",
            },
        },
        "Гайды": {
            1: {"A": "Тема", "B": "Применимость", "C": "Источник", "D": "Текст", "E": "Статус", "F": "Дата", "G": "Ссылки"},
            2: {
                "A": "Замена моторного масла и масляного фильтра",
                "B": "Все Carisma 1.6 бензин (4G92)",
                "C": "pdf pages 1-2",
                "D": "# Замена масла\n\nШаги гайда своими словами.",
                "E": "Одобрено",
                "F": "2027-01-01",
                "G": "local.pdf#page=2 (страницы PDF 2)",
            },
        },
    }
