from __future__ import annotations

import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from .guides import GuideStore
from .matching import normalize_title, profile_signature, stable_item_id
from .models import (
    MAINTENANCE_GROUP_CODE,
    OPTION_AIR_CONDITIONING,
    OPTION_FRONT_FOG_LIGHTS,
    OPTION_POWER_STEERING,
    Applicability,
    BodyType,
    CarProfile,
    FitStatus,
    Group,
    Guide,
    OemNumber,
    Part,
    PartKind,
    RestyleVersion,
    Transmission,
    TransmissionKind,
    Variant,
)
from .providers import InMemoryCatalogProvider

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

NS = {"m": MAIN_NS, "r": REL_NS, "pr": PKG_REL_NS}

DEFAULT_GROUPS: tuple[Group, ...] = (
    Group(MAINTENANCE_GROUP_CODE, "ТО и расходники", 10),
    Group("engine", "Двигатель", 20),
    Group("transmission", "Коробка передач и сцепление", 30),
    Group("suspension_steering", "Подвеска и рулевое", 40),
    Group("brakes", "Тормоза", 50),
    Group("wheels", "Колёса", 60),
    Group("body_interior", "Кузов и салон", 70),
    Group("electrics", "Электрика", 80),
    Group("car_audio", "Автозвук", 90),
)

FLUID_TITLES = frozenset(
    {
        "Масло моторное",
        "Масло в МКПП (жидкость)",
        "Жидкость ГУР",
        "Тормозная жидкость",
        "Антифриз / ОЖ",
    }
)


def _r2(restyle: RestyleVersion, status: FitStatus) -> dict[RestyleVersion, FitStatus]:
    return {restyle: status}


def build_to_applicability_rules() -> dict[str, Applicability]:
    rules: dict[str, Applicability] = {
        "Масло моторное": Applicability(
            engines=("4G92",),
            atmospheric_only=True,
            scope_mismatch_status=FitStatus.FIT_CHECK,
            note="Данные для атмосферного 1.6 4G92 — на другом моторе или турбо-тюнинге сверять допуски и объём",
        ),
        "Фильтр масляный": Applicability(engines=("4G92",), transmission_kinds=(TransmissionKind.MT,)),
        "Фильтр воздушный": Applicability(engines=("4G92",), transmission_kinds=(TransmissionKind.MT,)),
        "Фильтр салонный": Applicability(
            engines=("4G92",),
            transmission_kinds=(TransmissionKind.MT,),
            default_status=FitStatus.FIT_CHECK,
            note="Наличие и тип отсека за бардачком зависят от исполнения — проверить на машине",
            how_to_check_on_car="Заглянуть в отсек за бардачком: бумажный фильтр, пластиковая заглушка или электронный ионизатор",
        ),
        "Фильтр топливный тонкой очистки (в баке)": Applicability(
            restyle_status=_r2(RestyleVersion.RESTYLE_2, FitStatus.FIT_CONFIRMED),
            default_status=FitStatus.FIT_CHECK,
            note="Подтверждено на 2 рест — для этой версии проверить состав модуля бензонасоса",
            how_to_check_on_car="Сверить устройство модуля бензонасоса под подушкой заднего сиденья",
        ),
        "Фильтр топливный грубой очистки (сетка)": Applicability(
            restyle_status=_r2(RestyleVersion.RESTYLE_2, FitStatus.FIT_CONFIRMED),
            default_status=FitStatus.FIT_CHECK,
            note="Подтверждено на 2 рест — для этой версии проверить тип сетки на насосе",
            how_to_check_on_car="Осмотреть заборную сетку на бензонасосе",
        ),
        "Фильтр топливный тонкой очистки (под капотом, проходной)": Applicability(
            restyle_status={
                RestyleVersion.PRE_RESTYLE: FitStatus.FIT_CHECK,
                RestyleVersion.RESTYLE_1: FitStatus.FIT_CHECK,
                RestyleVersion.RESTYLE_2: FitStatus.NOT_FIT,
            },
            note="На 2 рест подтверждённо отсутствует; для дореста и 1 реста применимость проверяется на машине",
            how_to_check_on_car="Осмотреть топливную магистраль у корпуса воздушного фильтра — есть ли на трубках проходной фильтр",
        ),
        "Свечи зажигания": Applicability(engines=("4G92",)),
        "Высоковольтные провода (комплект)": Applicability(engines=("4G92",)),
        "Комплект ГРМ": Applicability(engines=("4G92",)),
        "Ремень ГРМ": Applicability(engines=("4G92",)),
        "Ролик натяжной ГРМ": Applicability(engines=("4G92",)),
        "Ролик обводной ГРМ": Applicability(engines=("4G92",)),
        "Помпа (водяной насос)": Applicability(engines=("4G92",)),
        "Приводной ремень генератора": Applicability(engines=("4G92",)),
        "Натяжитель приводного ремня генератора (в сборе / ролик)": Applicability(
            engines=("4G92",),
            default_status=FitStatus.FIT_CHECK,
            note="Разные номера — сборка или отдельный ролик; уточнять объём поставки по артикулу",
        ),
        "Приводной ремень ГУР + кондиционера": Applicability(
            required_options=(OPTION_POWER_STEERING, OPTION_AIR_CONDITIONING),
        ),
        "Масло в МКПП (жидкость)": Applicability(
            transmission_kinds=(TransmissionKind.MT,),
            transmissions=("JB3",),
            follow_actual_transmission=True,
        ),
        "Жидкость ГУР": Applicability(required_options=(OPTION_POWER_STEERING,)),
        "Тормозная жидкость": Applicability(
            restyle_status=_r2(RestyleVersion.RESTYLE_2, FitStatus.FIT_CONFIRMED),
            default_status=FitStatus.FIT_CHECK,
            note="Проверено на машине автора записи (2 рест) — для другой версии сверить применимость",
        ),
        "Антифриз / ОЖ": Applicability(
            restyle_status=_r2(RestyleVersion.RESTYLE_2, FitStatus.FIT_CONFIRMED),
            default_status=FitStatus.FIT_CHECK,
            note="Проверено на машине автора записи (2 рест) — для другой версии сверить применимость",
        ),
        "Лампа основной фары (ближний + дальний)": Applicability(
            restyle_status={
                RestyleVersion.PRE_RESTYLE: FitStatus.FIT_CHECK,
                RestyleVersion.RESTYLE_1: FitStatus.FIT_CHECK,
                RestyleVersion.RESTYLE_2: FitStatus.FIT_CONFIRMED,
            },
            note="Цоколь H4 подтверждён на 2 рест — на другой версии сверить маркировку на своей фаре",
            how_to_check_on_car="Проверить маркировку цоколя лампы на своей фаре (ожидаемый цоколь H4)",
        ),
        "Лампа передних габаритов": Applicability(
            restyle_status=_r2(RestyleVersion.RESTYLE_2, FitStatus.FIT_CONFIRMED),
            default_status=FitStatus.FIT_CHECK,
            note="Цоколь W5W проверен на 2 рест — для другой версии сверить на своей фаре",
        ),
        "Лампа ПТФ": Applicability(
            required_options=(OPTION_FRONT_FOG_LIGHTS,),
            default_status=FitStatus.FIT_CHECK,
            note="Только для установленных передних ПТФ; цоколь зависит от исполнения фары",
            how_to_check_on_car="Снять лампу из корпуса установленной передней ПТФ и сверить цоколь (H3 или H11)",
        ),
        "Щётки передние": Applicability(
            restyle_status=_r2(RestyleVersion.RESTYLE_2, FitStatus.FIT_CONFIRMED),
            default_status=FitStatus.FIT_CHECK,
            note="Параметры щёток проверены на 2 рест — сверить длину и крепление на своей машине",
        ),
        "Щётка задняя": Applicability(
            bodies=(BodyType.HATCHBACK,),
            restyle_status=_r2(RestyleVersion.RESTYLE_2, FitStatus.FIT_CONFIRMED),
            default_status=FitStatus.FIT_CHECK,
            note="Проверена на хэтчбеке 2 рест — для другой версии сверить длину",
        ),
        "Аккумулятор": Applicability(
            restyle_status=_r2(RestyleVersion.RESTYLE_2, FitStatus.FIT_CONFIRMED),
            default_status=FitStatus.FIT_CHECK,
            note="Габариты и ёмкость проверены на 2 рест — сверить посадочное место на своей машине",
            how_to_check_on_car="Сверить размеры площадки и ограничение по высоте корпуса АКБ",
        ),
        "Прокладка сливной пробки масляного поддона (кольцо)": Applicability(engines=("4G92",)),
        "Пробка сливная масляного поддона двигателя": Applicability(engines=("4G92",)),
    }
    return rules


def build_guide_applicability_rules() -> dict[str, Applicability]:
    rules: dict[str, Applicability] = {
        "Замена моторного масла и масляного фильтра": Applicability(
            engines=("4G92",),
            atmospheric_only=True,
            scope_mismatch_status=FitStatus.FIT_CHECK,
            note="Проверено для 1.6 4G92 — на другом моторе сверить объём и моменты",
        ),
        "Замена свечей зажигания": Applicability(
            engines=("4G92",),
            scope_mismatch_status=FitStatus.FIT_CHECK,
            note="Проверено для 1.6 4G92 — на других двигателях сверить тип свечей и зазор",
        ),
        "Замена ремня ГРМ, роликов и помпы": Applicability(
            engines=("4G92",),
            note="Гайд относится только к мотору 4G92 — для других двигателей свои процедура и детали",
        ),
        "Замена воздушного и салонного фильтров": Applicability(
            engines=("4G92",),
            scope_mismatch_status=FitStatus.FIT_CHECK,
            note="Артикулы воздушного фильтра даны для 4G92 — под своим мотором сверить OEM",
        ),
        "Замена топливных фильтров (в баке и под капотом)": Applicability(),
        "Замена масла в МКП F5MR1 (Renault JB3)": Applicability(
            transmission_kinds=(TransmissionKind.MT,),
            transmissions=("JB3",),
            follow_actual_transmission=True,
        ),
        "Замена жидкости ГУР (гидроусилителя руля)": Applicability(
            required_options=(OPTION_POWER_STEERING,),
        ),
        "Замена тормозной жидкости и прокачка тормозов": Applicability(),
        "Замена антифриза (охлаждающей жидкости)": Applicability(),
    }
    return rules


TO_APPLICABILITY_RULES = build_to_applicability_rules()
GUIDE_APPLICABILITY_RULES = build_guide_applicability_rules()


def _cell_text(cell: ET.Element) -> str:
    ctype = cell.attrib.get("t")
    if ctype == "inlineStr":
        return "".join(t.text or "" for t in cell.iter(f"{{{MAIN_NS}}}t"))
    v = cell.find("m:v", NS)
    if v is None:
        return ""
    return v.text or ""


def read_workbook_rows(path: str | Path) -> dict[str, dict[int, dict[str, str]]]:
    out: dict[str, dict[int, dict[str, str]]] = {}
    with zipfile.ZipFile(path) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sst = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sst.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{MAIN_NS}}}t")))

        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_targets = {
            rel.attrib["Id"]: rel.attrib["Target"]
            for rel in rels.findall("pr:Relationship", NS)
        }
        for sh in wb.findall("m:sheets/m:sheet", NS):
            name = sh.attrib["name"]
            rid = sh.attrib[f"{{{REL_NS}}}id"]
            target = rel_targets[rid]
            if target.startswith("/"):
                sheet_path = target.lstrip("/")
            elif target.startswith("xl/"):
                sheet_path = target
            else:
                sheet_path = posixpath.normpath(posixpath.join("xl", target))
            root = ET.fromstring(zf.read(sheet_path))
            rows: dict[int, dict[str, str]] = {}
            for c in root.findall(".//m:sheetData/m:row/m:c", NS):
                ref = c.attrib.get("r", "")
                letters = "".join(ch for ch in ref if ch.isalpha())
                digits = "".join(ch for ch in ref if ch.isdigit())
                if not letters or not digits:
                    continue
                row_num = int(digits)
                if c.attrib.get("t") == "s":
                    v = c.find("m:v", NS)
                    text = shared[int(v.text)] if v is not None and v.text is not None else ""
                else:
                    text = _cell_text(c)
                rows.setdefault(row_num, {})[letters] = text
            out[name] = rows
    return out


def split_top_level(text: str, separators: str = ";") -> list[str]:
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch in separators and depth == 0:
            chunk = "".join(current).strip()
            if chunk:
                parts.append(chunk)
            current = []
        else:
            current.append(ch)
    chunk = "".join(current).strip()
    if chunk:
        parts.append(chunk)
    return parts


def _split_label_paren(segment: str) -> tuple[str, str]:
    s = segment.strip()
    if s.endswith(")") and "(" in s:
        idx = s.find("(")
        inner = s[idx + 1 : -1].strip()
        head = s[:idx].strip()
        if head and inner:
            return head, inner
    return s, ""


def parse_oem_numbers(cell_text: str) -> tuple[OemNumber, ...]:
    text = cell_text.strip()
    if not text or text in {"—", "-", "–"}:
        return ()
    result: list[OemNumber] = []
    seen: set[str] = set()
    for chunk in split_top_level(text, separators=";,"):
        head, label = _split_label_paren(chunk)
        code = " ".join(head.split()).strip(" ;,")
        if code and code.upper() not in seen:
            seen.add(code.upper())
            result.append(OemNumber(code=code, label=label))
    return tuple(result)


def parse_variants(cell_text: str) -> tuple[Variant, ...]:
    result: list[Variant] = []
    for chunk in split_top_level(cell_text, separators=";"):
        head, label = _split_label_paren(chunk)
        if "—" in head:
            brand_part, code_part = head.split("—", 1)
            brand = " ".join(brand_part.split()).strip(" -")
            code = " ".join(code_part.split()).strip(" -")
        else:
            brand = ""
            code = " ".join(head.split()).strip(" -")
        if code:
            result.append(Variant(brand=brand, code=code, label=label))
    return tuple(result)


def load_owner_profile(path: str | Path) -> CarProfile:
    sheets = read_workbook_rows(path)
    sheet = sheets.get("Моя машина")
    if not sheet:
        raise ValueError(f"В файле {path} нет листа «Моя машина»")

    fields: dict[str, str] = {}
    for row in sheet.values():
        key = row.get("A", "").strip().lower()
        if key:
            fields[key] = row.get("B", "").strip()

    year_match = re.search(r"(?:19|20)\d{2}", fields.get("дата выпуска", ""))
    year = int(year_match.group(0)) if year_match else 2001

    restyle_text = fields.get("клубная версия", "")
    restyle = RestyleVersion.RESTYLE_2
    for candidate in RestyleVersion:
        if candidate.value in restyle_text:
            restyle = candidate
            break
    else:
        restyle = RestyleVersion.RESTYLE_1 if year <= 2000 else RestyleVersion.RESTYLE_2

    body_text = fields.get("кузов", "").lower()
    body = BodyType.SEDAN if "седан" in body_text else BodyType.HATCHBACK

    engine_text = fields.get("двигатель", "")
    engine_match = re.search(r"4G\d{2}", engine_text, flags=re.IGNORECASE)
    engine_code = engine_match.group(0).upper() if engine_match else "4G92"
    turbocharged = "турбо" in engine_text.lower() and "атмосфер" not in engine_text.lower()

    tx_text = fields.get("кпп штатная и фактическая", "JB3")
    tx_kind = TransmissionKind.AT if "акпп" in tx_text.lower() else TransmissionKind.MT
    transmission = Transmission.parse(tx_text or "JB3", kind=tx_kind)

    trim_name = fields.get("комплектация", "")
    options: set[str] = set()
    ac_ps = fields.get("кондиционер / гур", "")
    ac_ps_parts = [p.strip().lower() for p in ac_ps.split("/")]
    if len(ac_ps_parts) >= 2:
        if ac_ps_parts[0].startswith("да"):
            options.add(OPTION_AIR_CONDITIONING)
        if ac_ps_parts[1].startswith("да"):
            options.add(OPTION_POWER_STEERING)

    return CarProfile(
        restyle=restyle,
        year=year,
        body=body,
        engine_code=engine_code,
        factory_transmission=transmission,
        trim_name=trim_name,
        options=frozenset(options),
        turbocharged=turbocharged,
    )


@dataclass(frozen=True)
class WorkbookData:
    provider: InMemoryCatalogProvider
    guide_store: GuideStore
    source_profile: CarProfile


def load_workbook_data(path: str | Path) -> WorkbookData:
    sheets = read_workbook_rows(path)
    source_profile = load_owner_profile(path)
    signature = profile_signature(source_profile)

    to_sheet = sheets.get("ТО и расходники", {})
    parts: list[Part] = []
    for row_num in sorted(to_sheet):
        row = to_sheet[row_num]
        if row_num == 1 or row.get("A", "").strip().lower() == "позиция":
            continue
        title = normalize_title(row.get("A", ""))
        if not title:
            continue
        kind = PartKind.FLUID if title in FLUID_TITLES else PartKind.PART
        rule = TO_APPLICABILITY_RULES.get(title)
        if rule is None:
            raw_e = row.get("E", "").strip()
            rule = Applicability(
                default_status=FitStatus.FIT_CHECK,
                note=f"Применимость требует ручной проверки: {raw_e}" if raw_e else "Новая позиция — применимость требует проверки",
            )
        raw_b = row.get("B", "").strip()
        raw_c = row.get("C", "").strip()
        parts.append(
            Part(
                id=stable_item_id(MAINTENANCE_GROUP_CODE, title),
                group_code=MAINTENANCE_GROUP_CODE,
                title=title,
                kind=kind,
                oem_numbers=parse_oem_numbers(raw_b) if kind == PartKind.PART or raw_b not in {"", "—"} else (),
                variants=() if kind == PartKind.FLUID else parse_variants(raw_c),
                products=tuple(split_top_level(raw_c, separators=";")) if kind == PartKind.FLUID else (),
                specifications=row.get("D", "").strip(),
                personal_notes=row.get("F", "").strip(),
                applicability=rule,
                verified_profile_key=signature,
            )
        )

    guides_sheet = sheets.get("Гайды", {})
    guides: list[Guide] = []
    for row_num in sorted(guides_sheet):
        row = guides_sheet[row_num]
        if row_num == 1 or row.get("A", "").strip().lower() == "тема":
            continue
        title = normalize_title(row.get("A", ""))
        body = row.get("D", "").strip()
        if not title or not body:
            continue
        rule = GUIDE_APPLICABILITY_RULES.get(title, Applicability(default_status=FitStatus.FIT_CHECK))
        guides.append(
            Guide(
                id=stable_item_id(MAINTENANCE_GROUP_CODE, title),
                group_code=MAINTENANCE_GROUP_CODE,
                title=title,
                body_markdown=body,
                applicability_text=row.get("B", "").strip(),
                status_label=row.get("E", "").strip(),
                source_links=row.get("G", "").strip(),
                applicability=rule,
            )
        )

    groups = list(DEFAULT_GROUPS)
    return WorkbookData(
        provider=InMemoryCatalogProvider(groups, parts),
        guide_store=GuideStore(guides),
        source_profile=source_profile,
    )
