from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from carisma_parts.importers import load_workbook_data, parse_oem_numbers, parse_variants
from carisma_parts.models import (
    MAINTENANCE_GROUP_CODE,
    BodyType,
    FitStatus,
    PartKind,
    RestyleVersion,
    Transmission,
)

REAL_XLSX = Path(r"D:\Projects\carisma-parts-inbox\to-main.xlsx")


class ImporterParsingTests(unittest.TestCase):
    def test_oem_numbers_keep_label_and_clean_code(self) -> None:
        parsed = parse_oem_numbers("MR910759, MZ690109 (водительская); MR910765 (пассажирская)")
        self.assertEqual([(o.code, o.label) for o in parsed], [
            ("MR910759", ""),
            ("MZ690109", "водительская"),
            ("MR910765", "пассажирская"),
        ])
        self.assertEqual(parse_oem_numbers("—"), ())

    def test_variants_handle_em_dash_variants_and_notes(self) -> None:
        variants = parse_variants("MANN-FILTER — W 610/3; LYNXauto —SPE5517; INA — 530030230 (ремень + помпа)")
        self.assertEqual(variants[0].brand, "MANN-FILTER")
        self.assertEqual(variants[0].code, "W 610/3")
        self.assertEqual(variants[1].brand, "LYNXauto")
        self.assertEqual(variants[1].code, "SPE5517")
        self.assertEqual(variants[2].label, "ремень + помпа")


class WorkbookImportTests(unittest.TestCase):
    def setUp(self) -> None:
        from tests.helpers import sample_sheets, write_test_xlsx

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.path = self.tmp / "to-test.xlsx"
        self.sheets = sample_sheets()
        write_test_xlsx(self.path, self.sheets)
        self.data = load_workbook_data(self.path)

    def test_owner_profile_from_sheet(self) -> None:
        p = self.data.source_profile
        self.assertEqual(p.year, 2001)
        self.assertEqual(p.restyle, RestyleVersion.RESTYLE_2)
        self.assertEqual(p.body, BodyType.HATCHBACK)
        self.assertEqual(p.engine_code, "4G92")
        self.assertEqual(p.factory_transmission.family, "JB3")
        self.assertEqual(p.trim_name, "Classic")

    def test_part_ids_stable_when_rows_reordered(self) -> None:
        before = {m.part.title: m.part.id for m in self.data.provider.list_parts(self.data.source_profile)}
        reordered = dict(self.sheets)
        old_rows = self.sheets["ТО и расходники"]
        new_rows: dict[int, dict[str, object]] = {1: old_rows[1]}
        source_rows = [r for r in sorted(old_rows) if r != 1]
        for new_idx, old_idx in enumerate(reversed(source_rows), start=2):
            new_rows[new_idx] = old_rows[old_idx]
        reordered["ТО и расходники"] = new_rows
        path2 = self.tmp / "to-reordered.xlsx"
        from tests.helpers import write_test_xlsx

        write_test_xlsx(path2, reordered)
        data2 = load_workbook_data(path2)
        after = {m.part.title: m.part.id for m in data2.provider.list_parts(self.data.source_profile)}
        self.assertEqual(before, after)

    def test_rules_applied_and_unknown_row_gets_safe_check_status(self) -> None:
        p = self.data.source_profile
        items = self.data.provider.list_parts(p, include_not_fit=True)
        by_title = {m.part.title: m for m in items}

        fuel_under_hood = by_title["Фильтр топливный тонкой очистки (под капотом, проходной)"]
        self.assertEqual(fuel_under_hood.status, FitStatus.NOT_FIT)

        gearbox_oil = by_title["Масло в МКПП (жидкость)"]
        self.assertEqual(gearbox_oil.part.kind, PartKind.FLUID)
        self.assertEqual(len(gearbox_oil.part.products), 2)
        self.assertEqual(len(gearbox_oil.part.oem_numbers), 1)

        oil = by_title["Масло моторное"]
        self.assertEqual(oil.part.kind, PartKind.FLUID)
        self.assertEqual(oil.part.oem_numbers, ())
        self.assertIn("Я лил оба", oil.part.personal_notes)

        unknown = by_title["Новая позиция участника"]
        self.assertEqual(unknown.status, FitStatus.FIT_CHECK)

    def test_swap_changes_linked_gearbox_oil(self) -> None:
        swapped = replace(
            self.data.source_profile,
            installed_transmission=Transmission.parse("F5M42"),
        )
        items = self.data.provider.list_parts(swapped, include_not_fit=True)
        by_title = {m.part.title: m for m in items}
        self.assertEqual(by_title["Масло в МКПП (жидкость)"].status, FitStatus.NOT_FIT)
        self.assertEqual(by_title["Щётка задняя"].status, FitStatus.FIT_CONFIRMED)

    def test_guide_store_separates_body_and_links(self) -> None:
        p = self.data.source_profile
        guides = self.data.guide_store.list_guides(p)
        self.assertEqual(len(guides), 1)
        g = guides[0].guide
        self.assertNotIn("local.pdf", g.body_markdown)
        self.assertIn("local.pdf#page=2", g.source_links)
        self.assertIsNotNone(self.data.guide_store.get_guide(g.id))


@unittest.skipUnless(REAL_XLSX.exists(), "Реальный файл to-main.xlsx вне Git не найден — интеграционный тест пропущен")
class RealWorkbookSmokeTest(unittest.TestCase):
    def test_real_workbook_loads_all_rows_and_guides(self) -> None:
        data = load_workbook_data(REAL_XLSX)
        p = data.source_profile
        self.assertEqual(p.restyle, RestyleVersion.RESTYLE_2)
        self.assertEqual(p.engine_code, "4G92")

        parts_all = data.provider.list_parts(p, include_not_fit=True)
        self.assertEqual(len(parts_all), 29)

        default_titles = [m.part.title for m in data.provider.list_parts(p)]
        self.assertNotIn("Фильтр топливный тонкой очистки (под капотом, проходной)", default_titles)
        self.assertNotIn("Лампа ПТФ", default_titles)

        guides = data.guide_store.list_guides(p)
        self.assertEqual(len(guides), 9)


if __name__ == "__main__":
    unittest.main()
