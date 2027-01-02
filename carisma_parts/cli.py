from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .guides import GuideStore
from .importers import DEFAULT_GROUPS, load_workbook_data
from .matching import suggest_restyle_versions
from .mock_data import build_mock_guide_store, build_mock_profile, build_mock_provider
from .models import (
    BODY_LABELS,
    FIT_STATUS_LABELS,
    MAINTENANCE_GROUP_CODE,
    OPTION_AIR_CONDITIONING,
    OPTION_FRONT_FOG_LIGHTS,
    OPTION_POWER_STEERING,
    RESTYLE_LABELS,
    BodyType,
    CarProfile,
    PartMatch,
    RestyleVersion,
    Transmission,
    TransmissionKind,
)
from .providers import CatalogProvider

_VERIFIED_PROFILE_LABEL = "2 рест Classic, 1.6 4G92, МКП JB3 (автор таблицы ТО)"


def _add_profile_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--preset", choices=["owner"], default=None, help="Профиль машины владельца из листа «Моя машина»")
    parser.add_argument("--restyle", choices=[r.value for r in RestyleVersion], default=None, help="Клубная версия")
    parser.add_argument("--year", type=int, default=None, help="Год выпуска (2001 требует явного --restyle)")
    parser.add_argument("--body", choices=[b.value for b in BodyType], default=None, help="Тип кузова")
    parser.add_argument("--engine", default=None, help="Код двигателя, например 4G92")
    parser.add_argument("--transmission", default=None, help="Заводская КПП: JB3, F5MR1, F5M42 и т.п.")
    parser.add_argument("--transmission-kind", choices=["MT", "AT"], default=None, help="Тип заводской КПП")
    parser.add_argument("--actual-transmission", default=None, help="Фактически установленная КПП после свапа (применяется только к узлам КПП)")
    parser.add_argument("--actual-transmission-kind", choices=["MT", "AT"], default="MT", help="Тип установленной КПП")
    parser.add_argument("--trim", default=None, help="Название комплектации, например Classic")
    parser.add_argument("--no-ac", action="store_true", help="Без кондиционера")
    parser.add_argument("--no-ps", action="store_true", help="Без ГУР")
    parser.add_argument("--front-fog-lights", action="store_true", help="Установлены передние ПТФ")
    parser.add_argument("--turbo", action="store_true", help="Турбо-тюнинг двигателя")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="carisma-parts",
        description="Проверочный CLI каталога Carisma: комплектация, применимость, свап КПП, гайды.",
    )
    parser.add_argument(
        "--workbook",
        default=None,
        help="Путь к to-main.xlsx (если не задан — встроенные mock-данные)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_groups = sub.add_parser("groups", help="Список разделов каталога")
    _add_profile_args(p_groups)
    p_groups.add_argument("--json", action="store_true")

    p_parts = sub.add_parser("parts", help="Список позиций с применимостью для машины")
    _add_profile_args(p_parts)
    p_parts.add_argument("--group", default=None, help="Код раздела (например maintenance или transmission)")
    p_parts.add_argument("--show-not-fit", action="store_true", help="Показывать также подтверждённо неподходящие позиции")
    p_parts.add_argument("--json", action="store_true", help="Вывод в JSON")

    p_guides = sub.add_parser("guides", help="Список гайдов, подходящих профилю")
    _add_profile_args(p_guides)
    p_guides.add_argument("--group", default=MAINTENANCE_GROUP_CODE, help="Код раздела гайдов")
    p_guides.add_argument("--show-not-fit", action="store_true")
    p_guides.add_argument("--json", action="store_true")

    p_guide = sub.add_parser("guide", help="Показать один гайд целиком по его id")
    p_guide.add_argument("--id", required=True, help="ID гайда из команды guides")
    p_guide.add_argument("--json", action="store_true")

    return parser


def _build_profile(args: argparse.Namespace, source_profile: CarProfile | None) -> CarProfile:
    has_explicit_fields = any(
        getattr(args, name, None) is not None
        for name in ("restyle", "year", "body", "engine", "transmission", "trim")
    )
    if args.preset == "owner" and source_profile is None:
        raise ValueError("Профиль --preset owner доступен только с флагом --workbook (лист «Моя машина»).")

    base = source_profile if source_profile is not None and (args.preset == "owner" or not has_explicit_fields) else None
    base = base or build_mock_profile()

    restyle = base.restyle
    year = base.year
    if args.restyle is not None or args.year is not None:
        year = args.year if args.year is not None else year
        if args.restyle is not None:
            restyle = RestyleVersion(args.restyle)
        else:
            suggestions = suggest_restyle_versions(year)
            if len(suggestions) > 1:
                codes = ", ".join(s.value for s in suggestions)
                labels = ", ".join(RESTYLE_LABELS[s] for s in suggestions)
                raise ValueError(
                    f"Для {year} года подходят обе версии: {codes} ({labels}). "
                    f"Укажи версию явно через --restyle (версия подтверждается по значку Mitsubishi и разъёму OBD-II, "
                    f"по одному году не угадывается)."
                )
            restyle = suggestions[0]

    body = BodyType(args.body) if args.body is not None else base.body
    engine_code = (args.engine or base.engine_code).upper()

    tx_kind = TransmissionKind(args.transmission_kind) if args.transmission_kind else base.factory_transmission.kind
    factory_tx = (
        Transmission.parse(args.transmission, kind=tx_kind)
        if args.transmission is not None
        else base.factory_transmission
    )

    installed_tx = None
    if args.actual_transmission:
        installed_tx = Transmission.parse(
            args.actual_transmission,
            kind=TransmissionKind(args.actual_transmission_kind),
        )

    options = set(base.options)
    if args.no_ac:
        options.discard(OPTION_AIR_CONDITIONING)
    if args.no_ps:
        options.discard(OPTION_POWER_STEERING)
    if args.front_fog_lights:
        options.add(OPTION_FRONT_FOG_LIGHTS)

    is_custom_profile = has_explicit_fields and args.preset != "owner"
    turbocharged = bool(args.turbo) or (base.turbocharged and not is_custom_profile)
    trim_name = args.trim if args.trim is not None else ("" if is_custom_profile else base.trim_name)

    return CarProfile(
        restyle=restyle,
        year=year,
        body=body,
        engine_code=engine_code,
        factory_transmission=factory_tx,
        trim_name=trim_name,
        installed_transmission=installed_tx,
        options=frozenset(options),
        turbocharged=turbocharged,
    )


def _load_sources(workbook: str | None) -> tuple[CatalogProvider, GuideStore, CarProfile | None, str]:
    if workbook:
        data = load_workbook_data(Path(workbook))
        return data.provider, data.guide_store, data.source_profile, f"Excel: {workbook}"
    return (
        build_mock_provider(),
        build_mock_guide_store(),
        None,
        "встроенные mock-данные (без файла Excel)",
    )


def _match_to_dict(m: PartMatch) -> dict[str, object]:
    return {
        "id": m.part.id,
        "group_code": m.part.group_code,
        "title": m.part.title,
        "kind": m.part.kind.value,
        "status": m.status.value,
        "reasons": list(m.reasons),
        "verified_on_other_profile": m.verified_on_other_profile,
        "how_to_check_on_car": m.how_to_check_on_car,
        "oem_numbers": [{"code": o.code, "label": o.label} for o in m.part.oem_numbers],
        "variants": [
            {"brand": v.brand, "code": v.code, "label": v.label, "source": v.source.value}
            for v in m.part.variants
        ],
        "products": list(m.part.products),
        "specifications": m.part.specifications,
        "personal_notes": m.part.personal_notes,
    }


def _print_part_match(m: PartMatch) -> None:
    badge = FIT_STATUS_LABELS[m.status]
    print(f"- [{badge}] {m.part.title} (id: {m.part.id})")
    if m.part.oem_numbers:
        oem_txt = ", ".join(o.code + (f" [{o.label}]" if o.label else "") for o in m.part.oem_numbers)
        print(f"    OEM: {oem_txt}")
    if m.part.products:
        print(f"    Продукты: {'; '.join(m.part.products[:4])}" + (f" и ещё {len(m.part.products) - 4}" if len(m.part.products) > 4 else ""))
    elif m.part.variants:
        sample = ", ".join(v.display_name() for v in m.part.variants[:4])
        more = f" и ещё {len(m.part.variants) - 4}" if len(m.part.variants) > 4 else ""
        print(f"    Аналоги ({len(m.part.variants)}): {sample}{more}")
    if m.reasons:
        print(f"    Причина/статус: {'; '.join(m.reasons)}")
    if m.verified_on_other_profile and m.status.value != "fit_check":
        print(f"    Внимание: проверено на другой комплектации ({_VERIFIED_PROFILE_LABEL}) — сверь применимость")
    if m.how_to_check_on_car:
        print(f"    Как проверить на машине: {m.how_to_check_on_car}")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        provider, guide_store, source_profile, source_label = _load_sources(args.workbook)

        if args.command == "guide":
            guide = guide_store.get_guide(args.id)
            if guide is None:
                raise ValueError(f"Гайд с id '{args.id}' не найден. Список id выводит команда guides.")
            if args.json:
                print(
                    json.dumps(
                        {
                            "id": guide.id,
                            "title": guide.title,
                            "applicability_text": guide.applicability_text,
                            "body_markdown": guide.body_markdown,
                            "source_links": guide.source_links,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0
            print(guide.body_markdown)
            if guide.source_links:
                print("\n---\nМатериалы и источники (выводятся отдельным блоком/кнопкой в приложении):\n")
                print(guide.source_links)
            return 0

        profile = _build_profile(args, source_profile)

        if args.command == "groups":
            groups = provider.list_groups(profile)
            if args.json:
                print(json.dumps([{"code": g.code, "title": g.title} for g in groups], ensure_ascii=False, indent=2))
                return 0
            print(f"Профиль: {profile.short_label()}\nИсточник: {source_label}\n")
            for g in groups:
                print(f"- {g.code}: {g.title}")
            return 0

        if args.command == "parts":
            matches = provider.list_parts(
                profile,
                group_code=args.group,
                include_not_fit=args.show_not_fit,
            )
            if args.json:
                payload = {
                    "profile": profile.short_label(),
                    "source": source_label,
                    "items": [_match_to_dict(m) for m in matches],
                }
                print(json.dumps(payload, ensure_ascii=False, indent=2))
                return 0
            print(f"Профиль: {profile.short_label()}")
            print(f"Источник: {source_label}")
            print(f"Показано позиций: {len(matches)}\n")
            current_group = None
            group_titles = {g.code: g.title for g in provider.list_groups(profile)}
            if not group_titles and args.group:
                group_titles = {g.code: g.title for g in DEFAULT_GROUPS}
            for m in matches:
                if m.part.group_code != current_group:
                    current_group = m.part.group_code
                    print(f"== {group_titles.get(current_group, current_group)} ==")
                _print_part_match(m)
            return 0

        if args.command == "guides":
            matches = guide_store.list_guides(
                profile,
                group_code=args.group,
                include_not_fit=args.show_not_fit,
            )
            if args.json:
                payload = [
                    {
                        "id": m.guide.id,
                        "title": m.guide.title,
                        "status": m.status.value,
                        "applicability_text": m.guide.applicability_text,
                        "reasons": list(m.reasons),
                    }
                    for m in matches
                ]
                print(json.dumps(payload, ensure_ascii=False, indent=2))
                return 0
            print(f"Профиль: {profile.short_label()}\nИсточник: {source_label}\nГайды ({len(matches)}):")
            for m in matches:
                badge = FIT_STATUS_LABELS[m.status]
                print(f"- [{badge}] {m.guide.title}\n    id: {m.guide.id}\n    Применимость: {m.guide.applicability_text}")
                if m.reasons:
                    print(f"    Примечание: {'; '.join(m.reasons)}")
            return 0
    except (ValueError, FileNotFoundError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2

    parser.error("Неизвестная команда")
    return 2
