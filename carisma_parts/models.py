from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping

MAINTENANCE_GROUP_CODE = "maintenance"
TRANSMISSION_GROUP_CODE = "transmission"

OPTION_AIR_CONDITIONING = "air_conditioning"
OPTION_POWER_STEERING = "power_steering"
OPTION_FRONT_FOG_LIGHTS = "front_fog_lights"
OPTION_ABS = "abs"

OPTION_LABELS = {
    OPTION_AIR_CONDITIONING: "кондиционер",
    OPTION_POWER_STEERING: "ГУР",
    OPTION_FRONT_FOG_LIGHTS: "передние ПТФ",
    OPTION_ABS: "ABS",
}


class RestyleVersion(str, Enum):
    PRE_RESTYLE = "pre_restyle"
    RESTYLE_1 = "restyle_1"
    RESTYLE_2 = "restyle_2"


class BodyType(str, Enum):
    HATCHBACK = "hatchback"
    SEDAN = "sedan"


class FitStatus(str, Enum):
    FIT_CONFIRMED = "fit_confirmed"
    FIT_CHECK = "fit_check"
    NOT_FIT = "not_fit"


class TransmissionKind(str, Enum):
    MT = "MT"
    AT = "AT"


class PartKind(str, Enum):
    PART = "part"
    FLUID = "fluid"


class VariantSource(str, Enum):
    CATALOG = "catalog"
    INSTALLED = "installed"


RESTYLE_LABELS = {
    RestyleVersion.PRE_RESTYLE: "дорестайлинг",
    RestyleVersion.RESTYLE_1: "1 рест",
    RestyleVersion.RESTYLE_2: "2 рест",
}

BODY_LABELS = {
    BodyType.HATCHBACK: "хэтчбек",
    BodyType.SEDAN: "седан",
}

FIT_STATUS_LABELS = {
    FitStatus.FIT_CONFIRMED: "подтверждено",
    FitStatus.FIT_CHECK: "требует проверки",
    FitStatus.NOT_FIT: "не подходит",
}

_TRANSMISSION_FAMILY_ALIASES = {
    "F5MR1": "JB3",
    "JB3": "JB3",
    "RENAULT JB3": "JB3",
    "F5MR2": "F5MR2",
    "F5MR3": "F5MR3",
    "F5MV1": "F5MV1",
    "F5M42": "F5M42",
    "F5M41": "F5M41",
    "W5M42": "W5M42",
}


def canonical_transmission_family(value: str) -> str:
    cleaned = " ".join(value.upper().split())
    if cleaned in _TRANSMISSION_FAMILY_ALIASES:
        return _TRANSMISSION_FAMILY_ALIASES[cleaned]
    for token in cleaned.replace("(", " ").replace(")", " ").replace("/", " ").split():
        if token in _TRANSMISSION_FAMILY_ALIASES:
            return _TRANSMISSION_FAMILY_ALIASES[token]
    return cleaned


@dataclass(frozen=True)
class Transmission:
    family: str
    kind: TransmissionKind
    code: str = ""
    club_name: str = ""
    manufacturer: str = ""
    shift_linkage: str = ""
    official_index: str | None = None

    @classmethod
    def parse(
        cls,
        raw: str,
        kind: TransmissionKind = TransmissionKind.MT,
        *,
        shift_linkage: str = "",
        manufacturer: str = "",
    ) -> Transmission:
        family = canonical_transmission_family(raw)
        upper = raw.upper()
        code = "F5MR1" if "F5MR1" in upper else (family if family else raw.strip())
        linkage = shift_linkage
        if not linkage and family == "JB3":
            linkage = "rod"
        if not manufacturer and family == "JB3":
            manufacturer = "Renault"
        return cls(
            family=family,
            kind=kind,
            code=code,
            manufacturer=manufacturer,
            shift_linkage=linkage,
        )

    def display_name(self) -> str:
        if self.code and self.code != self.family:
            return f"{self.code} ({self.family})"
        return self.family


@dataclass(frozen=True)
class CarProfile:
    restyle: RestyleVersion
    year: int
    body: BodyType
    engine_code: str
    factory_transmission: Transmission
    trim_name: str = ""
    installed_transmission: Transmission | None = None
    options: frozenset[str] = frozenset()
    turbocharged: bool = False

    @property
    def effective_transmission(self) -> Transmission:
        return self.installed_transmission or self.factory_transmission

    def short_label(self) -> str:
        kind_label = "МКП" if self.factory_transmission.kind == TransmissionKind.MT else "АКПП"
        base = (
            f"{RESTYLE_LABELS[self.restyle]} ({self.restyle.value}), {self.year}, "
            f"{BODY_LABELS[self.body]}, {self.engine_code}, {kind_label} "
            f"{self.factory_transmission.family}"
        )
        if self.trim_name:
            base += f", {self.trim_name}"
        if self.installed_transmission:
            base += f", установлена КПП {self.installed_transmission.family}"
        return base


@dataclass(frozen=True)
class Applicability:
    restyles: tuple[RestyleVersion, ...] = ()
    bodies: tuple[BodyType, ...] = ()
    engines: tuple[str, ...] = ()
    transmission_kinds: tuple[TransmissionKind, ...] = ()
    transmissions: tuple[str, ...] = ()
    required_options: tuple[str, ...] = ()
    atmospheric_only: bool = False
    follow_actual_transmission: bool = False
    restyle_status: Mapping[RestyleVersion, FitStatus] = field(default_factory=dict)
    default_status: FitStatus = FitStatus.FIT_CONFIRMED
    scope_mismatch_status: FitStatus = FitStatus.NOT_FIT
    note: str = ""
    how_to_check_on_car: str = ""


@dataclass(frozen=True)
class OemNumber:
    code: str
    label: str = ""


@dataclass(frozen=True)
class Variant:
    brand: str
    code: str
    label: str = ""
    source: VariantSource = VariantSource.CATALOG

    def display_name(self) -> str:
        head = f"{self.brand} {self.code}".strip() if self.brand else self.code
        return f"{head} ({self.label})" if self.label else head


@dataclass(frozen=True)
class Group:
    code: str
    title: str
    sort_order: int = 0


@dataclass(frozen=True)
class Part:
    id: str
    group_code: str
    title: str
    kind: PartKind = PartKind.PART
    oem_numbers: tuple[OemNumber, ...] = ()
    variants: tuple[Variant, ...] = ()
    products: tuple[str, ...] = ()
    specifications: str = ""
    personal_notes: str = ""
    applicability: Applicability = field(default_factory=Applicability)
    verified_profile_key: str = ""


@dataclass(frozen=True)
class ApplicabilityCheck:
    status: FitStatus
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class PartMatch:
    part: Part
    status: FitStatus
    reasons: tuple[str, ...] = ()
    verified_on_other_profile: bool = False
    how_to_check_on_car: str = ""


@dataclass(frozen=True)
class Guide:
    id: str
    group_code: str
    title: str
    body_markdown: str
    applicability_text: str
    status_label: str = ""
    source_links: str = ""
    applicability: Applicability = field(default_factory=Applicability)


@dataclass(frozen=True)
class GuideMatch:
    guide: Guide
    status: FitStatus
    reasons: tuple[str, ...] = ()
