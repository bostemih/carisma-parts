from __future__ import annotations

from .guides import GuideStore
from .matching import profile_signature, stable_item_id
from .models import (
    MAINTENANCE_GROUP_CODE,
    OPTION_AIR_CONDITIONING,
    OPTION_FRONT_FOG_LIGHTS,
    OPTION_POWER_STEERING,
    TRANSMISSION_GROUP_CODE,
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
from .providers import MockCatalogProvider

MOCK_GROUPS: tuple[Group, ...] = (
    Group(MAINTENANCE_GROUP_CODE, "ТО и расходники", 10),
    Group(TRANSMISSION_GROUP_CODE, "Коробка передач и сцепление", 30),
)


def build_mock_profile() -> CarProfile:
    return CarProfile(
        restyle=RestyleVersion.RESTYLE_2,
        year=2001,
        body=BodyType.HATCHBACK,
        engine_code="4G92",
        factory_transmission=Transmission.parse("F5MR1 (JB3)"),
        trim_name="Classic",
        options=frozenset({OPTION_AIR_CONDITIONING, OPTION_POWER_STEERING}),
    )


def build_mock_provider() -> MockCatalogProvider:
    owner = build_mock_profile()
    sig = profile_signature(owner)
    parts = [
        Part(
            id=stable_item_id(MAINTENANCE_GROUP_CODE, "Масло моторное (mock)"),
            group_code=MAINTENANCE_GROUP_CODE,
            title="Масло моторное (mock)",
            kind=PartKind.FLUID,
            products=("5W-30 ACEA A3/B4 (mock)",),
            specifications="Объём ~3,8 л",
            applicability=Applicability(engines=("4G92",), atmospheric_only=True),
            verified_profile_key=sig,
        ),
        Part(
            id=stable_item_id(MAINTENANCE_GROUP_CODE, "Масло в МКПП (mock)"),
            group_code=MAINTENANCE_GROUP_CODE,
            title="Масло в МКПП (mock)",
            kind=PartKind.FLUID,
            oem_numbers=(OemNumber("MZ320901"),),
            specifications="GL-4 75W-80, 3,4 л — для JB3",
            applicability=Applicability(
                transmissions=("JB3",),
                transmission_kinds=(TransmissionKind.MT,),
                follow_actual_transmission=True,
            ),
            verified_profile_key=sig,
        ),
        Part(
            id=stable_item_id(MAINTENANCE_GROUP_CODE, "Проходной фильтр под капотом (mock)"),
            group_code=MAINTENANCE_GROUP_CODE,
            title="Проходной фильтр под капотом (mock)",
            oem_numbers=(OemNumber("MB957348"),),
            applicability=Applicability(
                restyle_status={
                    RestyleVersion.PRE_RESTYLE: FitStatus.FIT_CHECK,
                    RestyleVersion.RESTYLE_1: FitStatus.FIT_CHECK,
                    RestyleVersion.RESTYLE_2: FitStatus.NOT_FIT,
                },
                how_to_check_on_car="Посмотреть топливные трубки у воздушного фильтра",
            ),
            verified_profile_key=sig,
        ),
        Part(
            id=stable_item_id(MAINTENANCE_GROUP_CODE, "Щётка задняя (mock)"),
            group_code=MAINTENANCE_GROUP_CODE,
            title="Щётка задняя (mock)",
            oem_numbers=(OemNumber("MR910558"),),
            applicability=Applicability(bodies=(BodyType.HATCHBACK,)),
            verified_profile_key=sig,
        ),
        Part(
            id=stable_item_id(MAINTENANCE_GROUP_CODE, "Лампа ПТФ (mock)"),
            group_code=MAINTENANCE_GROUP_CODE,
            title="Лампа ПТФ (mock)",
            applicability=Applicability(
                required_options=(OPTION_FRONT_FOG_LIGHTS,),
                default_status=FitStatus.FIT_CHECK,
            ),
            verified_profile_key=sig,
        ),
        Part(
            id=stable_item_id(MAINTENANCE_GROUP_CODE, "Ремень ГУР + кондиционера (mock)"),
            group_code=MAINTENANCE_GROUP_CODE,
            title="Ремень ГУР + кондиционера (mock)",
            oem_numbers=(OemNumber("MD304887"),),
            applicability=Applicability(
                required_options=(OPTION_POWER_STEERING, OPTION_AIR_CONDITIONING),
            ),
            verified_profile_key=sig,
        ),
        Part(
            id=stable_item_id(TRANSMISSION_GROUP_CODE, "Комплект сцепления (mock)"),
            group_code=TRANSMISSION_GROUP_CODE,
            title="Комплект сцепления (mock)",
            variants=(Variant("MockBrand", "CL-JB3"),),
            applicability=Applicability(
                transmission_kinds=(TransmissionKind.MT,),
                transmissions=("JB3",),
            ),
            verified_profile_key=sig,
        ),
        Part(
            id=stable_item_id(TRANSMISSION_GROUP_CODE, "Комплект сцепления F5M42 (mock)"),
            group_code=TRANSMISSION_GROUP_CODE,
            title="Комплект сцепления F5M42 (mock)",
            variants=(Variant("MockBrand", "CL-F5M42"),),
            applicability=Applicability(
                transmission_kinds=(TransmissionKind.MT,),
                transmissions=("F5M42",),
            ),
            verified_profile_key=sig,
        ),
        Part(
            id=stable_item_id(TRANSMISSION_GROUP_CODE, "Привод кулисы: тяги JB3 (mock)"),
            group_code=TRANSMISSION_GROUP_CODE,
            title="Привод кулисы: тяги JB3 (mock)",
            applicability=Applicability(
                transmission_kinds=(TransmissionKind.MT,),
                transmissions=("JB3",),
            ),
            verified_profile_key=sig,
        ),
    ]
    return MockCatalogProvider(MOCK_GROUPS, parts)


def build_mock_guide_store() -> GuideStore:
    guide = Guide(
        id="mock-guide-oil",
        group_code=MAINTENANCE_GROUP_CODE,
        title="Замена масла (mock-гайд)",
        body_markdown="# Замена масла (mock)\n\nТестовый текст гайда без ссылок на источники.",
        applicability_text="1.6 4G92",
        source_links="https://example.com/mock-source.pdf#page=3",
        applicability=Applicability(engines=("4G92",)),
    )
    return GuideStore([guide])
