from __future__ import annotations

import unittest
from dataclasses import replace

from carisma_parts.matching import suggest_restyle_versions
from carisma_parts.mock_data import build_mock_profile, build_mock_provider
from carisma_parts.models import (
    MAINTENANCE_GROUP_CODE,
    OPTION_AIR_CONDITIONING,
    OPTION_FRONT_FOG_LIGHTS,
    OPTION_POWER_STEERING,
    TRANSMISSION_GROUP_CODE,
    BodyType,
    FitStatus,
    RestyleVersion,
    Transmission,
)


class RestyleSuggestionTests(unittest.TestCase):
    def test_2001_offers_both_restyles_without_guessing(self) -> None:
        self.assertEqual(
            suggest_restyle_versions(2001),
            (RestyleVersion.RESTYLE_1, RestyleVersion.RESTYLE_2),
        )

    def test_single_suggestions(self) -> None:
        self.assertEqual(suggest_restyle_versions(1997), (RestyleVersion.PRE_RESTYLE,))
        self.assertEqual(suggest_restyle_versions(2000), (RestyleVersion.RESTYLE_1,))
        self.assertEqual(suggest_restyle_versions(2003), (RestyleVersion.RESTYLE_2,))


class TransmissionTests(unittest.TestCase):
    def test_f5mr1_and_jb3_are_same_family(self) -> None:
        a = Transmission.parse("F5MR1")
        b = Transmission.parse("Renault JB3")
        self.assertEqual(a.family, "JB3")
        self.assertEqual(b.family, "JB3")
        self.assertEqual(a.code, "F5MR1")
        self.assertIsNone(a.official_index)
        self.assertEqual(a.shift_linkage, "rod")


class ApplicabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.owner = build_mock_profile()
        self.provider = build_mock_provider()

    def _find(self, matches, title_part: str):
        for m in matches:
            if title_part.lower() in m.part.title.lower():
                return m
        self.fail(f"Позиция '{title_part}' не найдена в выдаче")

    def test_under_hood_fuel_filter_excluded_on_restyle_2_but_shown_with_flag(self) -> None:
        default_items = self.provider.list_parts(self.owner, group_code=MAINTENANCE_GROUP_CODE)
        self.assertNotIn("Проходной", " ".join(m.part.title for m in default_items))

        all_items = self.provider.list_parts(
            self.owner, group_code=MAINTENANCE_GROUP_CODE, include_not_fit=True
        )
        item = self._find(all_items, "Проходной")
        self.assertEqual(item.status, FitStatus.NOT_FIT)
        self.assertTrue(item.how_to_check_on_car)

        pre = replace(self.owner, restyle=RestyleVersion.PRE_RESTYLE, year=1997)
        pre_item = self._find(
            self.provider.list_parts(pre, group_code=MAINTENANCE_GROUP_CODE), "Проходной"
        )
        self.assertEqual(pre_item.status, FitStatus.FIT_CHECK)

    def test_gearbox_swap_affects_only_transmission_bound_items(self) -> None:
        swapped = replace(
            self.owner,
            installed_transmission=Transmission.parse("F5M42"),
        )
        self.assertEqual(swapped.factory_transmission.family, "JB3")
        self.assertEqual(swapped.effective_transmission.family, "F5M42")

        maint_before = self.provider.list_parts(
            self.owner, group_code=MAINTENANCE_GROUP_CODE, include_not_fit=True
        )
        maint_after = self.provider.list_parts(
            swapped, group_code=MAINTENANCE_GROUP_CODE, include_not_fit=True
        )
        self.assertEqual(
            self._find(maint_before, "Щётка задняя").status,
            self._find(maint_after, "Щётка задняя").status,
        )
        self.assertEqual(self._find(maint_after, "Масло в МКПП").status, FitStatus.NOT_FIT)

        tx_matches = self.provider.list_parts(swapped, group_code=TRANSMISSION_GROUP_CODE)
        tx_titles = [m.part.title for m in tx_matches]
        self.assertIn("Комплект сцепления F5M42 (mock)", tx_titles)
        self.assertNotIn("Комплект сцепления (mock)", tx_titles)

    def test_body_options_and_turbo_constraints(self) -> None:
        sedan = replace(self.owner, body=BodyType.SEDAN)
        sedan_items = self.provider.list_parts(sedan, include_not_fit=True)
        self.assertEqual(self._find(sedan_items, "Щётка задняя").status, FitStatus.NOT_FIT)

        no_ac = replace(self.owner, options=frozenset({OPTION_POWER_STEERING}))
        no_ac_items = self.provider.list_parts(no_ac, include_not_fit=True)
        self.assertEqual(self._find(no_ac_items, "Ремень ГУР").status, FitStatus.NOT_FIT)

        no_ps = replace(self.owner, options=frozenset())
        no_ps_items = self.provider.list_parts(no_ps, include_not_fit=True)
        self.assertEqual(self._find(no_ps_items, "Ремень ГУР").status, FitStatus.NOT_FIT)

        with_fog = replace(self.owner, options=self.owner.options | {OPTION_FRONT_FOG_LIGHTS})
        fog_match = self._find(self.provider.list_parts(with_fog), "Лампа ПТФ")
        self.assertEqual(fog_match.status, FitStatus.FIT_CHECK)

        turbo = replace(self.owner, turbocharged=True)
        turbo_items = self.provider.list_parts(turbo, include_not_fit=True)
        self.assertEqual(self._find(turbo_items, "Масло моторное").status, FitStatus.NOT_FIT)


if __name__ == "__main__":
    unittest.main()
