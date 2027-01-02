from __future__ import annotations

from hashlib import sha1

from .models import (
    BODY_LABELS,
    MAINTENANCE_GROUP_CODE,
    OPTION_LABELS,
    RESTYLE_LABELS,
    TRANSMISSION_GROUP_CODE,
    Applicability,
    ApplicabilityCheck,
    CarProfile,
    FitStatus,
    RestyleVersion,
    canonical_transmission_family,
)


def normalize_title(title: str) -> str:
    return " ".join(title.split()).strip()


def stable_item_id(group_code: str, title: str) -> str:
    digest = sha1(normalize_title(title).encode("utf-8")).hexdigest()[:10]
    return f"{group_code}-{digest}"


def suggest_restyle_versions(year: int) -> tuple[RestyleVersion, ...]:
    if year <= 1998:
        return (RestyleVersion.PRE_RESTYLE,)
    if year == 1999:
        return (RestyleVersion.PRE_RESTYLE, RestyleVersion.RESTYLE_1)
    if year == 2000:
        return (RestyleVersion.RESTYLE_1,)
    if year == 2001:
        return (RestyleVersion.RESTYLE_1, RestyleVersion.RESTYLE_2)
    return (RestyleVersion.RESTYLE_2,)


def profile_signature(profile: CarProfile) -> str:
    family = canonical_transmission_family(profile.factory_transmission.family)
    return "|".join(
        [
            profile.restyle.value,
            profile.body.value,
            profile.engine_code.upper(),
            family,
            profile.trim_name.strip().lower(),
            str(int(profile.turbocharged)),
        ]
    )


def _join_labels(labels: list[str]) -> str:
    return ", ".join(labels)


def evaluate_applicability(
    rule: Applicability,
    profile: CarProfile,
    *,
    group_code: str = MAINTENANCE_GROUP_CODE,
) -> ApplicabilityCheck:
    reasons: list[str] = []

    if rule.restyles and profile.restyle not in rule.restyles:
        allowed = _join_labels([RESTYLE_LABELS[r] for r in rule.restyles])
        reasons.append(f"Позиция для версий ({allowed}), у машины: {RESTYLE_LABELS[profile.restyle]}")

    if rule.bodies and profile.body not in rule.bodies:
        allowed = _join_labels([BODY_LABELS[b] for b in rule.bodies])
        reasons.append(f"Позиция для кузова: {allowed}; у машины: {BODY_LABELS[profile.body]}")

    if rule.engines and profile.engine_code.upper() not in {e.upper() for e in rule.engines}:
        reasons.append(f"Указана применимость для двигателя {_join_labels(list(rule.engines))}; у машины: {profile.engine_code}")

    use_actual = rule.follow_actual_transmission or group_code == TRANSMISSION_GROUP_CODE
    tx = profile.effective_transmission if use_actual else profile.factory_transmission

    if rule.transmission_kinds and tx.kind not in rule.transmission_kinds:
        kinds_label = " / ".join(k.value for k in rule.transmission_kinds)
        reasons.append(f"Нужна коробка типа {kinds_label}; учитывается КПП: {tx.family} ({tx.kind.value})")

    if rule.transmissions:
        wanted = {canonical_transmission_family(t) for t in rule.transmissions}
        actual_family = canonical_transmission_family(tx.family)
        if actual_family not in wanted:
            note_suffix = " (учтена установленная после свапа КПП)" if use_actual and profile.installed_transmission else ""
            reasons.append(
                f"Позиция для КПП {_join_labels(list(rule.transmissions))}; подбор идёт для {tx.family}{note_suffix}"
            )

    profile_options = set(profile.options)
    for opt in rule.required_options:
        if opt not in profile_options:
            reasons.append(f"Требуется опция: {OPTION_LABELS.get(opt, opt)} — на машине она не указана или отсутствует")

    if rule.atmospheric_only and profile.turbocharged:
        reasons.append("Данные относятся к атмосферному мотору и на турбо-тюнинг напрямую не переносятся")

    if reasons:
        return ApplicabilityCheck(status=rule.scope_mismatch_status, reasons=tuple(reasons))

    status = rule.restyle_status.get(profile.restyle, rule.default_status)
    out_reasons: list[str] = []
    if status == FitStatus.FIT_CHECK:
        out_reasons.append(rule.note or "Применимость к этой версии/комплектации требует проверки на самой машине")
    elif status == FitStatus.NOT_FIT:
        version_label = RESTYLE_LABELS[profile.restyle]
        out_reasons.append(f"Для версии «{version_label}» позиция подтверждённо не применяется")
        if rule.note:
            out_reasons.append(rule.note)

    return ApplicabilityCheck(status=status, reasons=tuple(out_reasons))
