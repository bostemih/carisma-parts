from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from carisma_parts.cli import main
from tests.helpers import sample_sheets, write_test_xlsx


class CliTests(unittest.TestCase):
    def _run(self, argv: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_mock_parts_json(self) -> None:
        code, out, _ = self._run(["parts", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertTrue(payload["items"])
        self.assertIn("profile", payload)

    def test_swap_via_cli_changes_only_transmission_group(self) -> None:
        code, out, _ = self._run(
            ["parts", "--group", "transmission", "--actual-transmission", "F5M42", "--json"]
        )
        self.assertEqual(code, 0)
        titles = [i["title"] for i in json.loads(out)["items"]]
        self.assertIn("Комплект сцепления F5M42 (mock)", titles)
        self.assertNotIn("Комплект сцепления (mock)", titles)

        code, out2, _ = self._run(
            ["parts", "--group", "maintenance", "--actual-transmission", "F5M42", "--show-not-fit", "--json"]
        )
        self.assertEqual(code, 0)
        items = json.loads(out2)["items"]
        belt = next(i for i in items if "Ремень ГУР" in i["title"])
        self.assertEqual(belt["status"], "fit_confirmed")

    def test_year_2001_requires_explicit_restyle(self) -> None:
        code, _, err = self._run(["parts", "--year", "2001", "--json"])
        self.assertEqual(code, 2)
        self.assertIn("restyle_1", err)
        self.assertIn("restyle_2", err)

        code_ok, out_ok, _ = self._run(
            ["parts", "--year", "2001", "--restyle", "restyle_1", "--json"]
        )
        self.assertEqual(code_ok, 0)
        self.assertIn("restyle_1", json.loads(out_ok)["profile"])

    def test_custom_profile_does_not_inherit_owner_trim(self) -> None:
        code, out, _ = self._run(
            ["--workbook", self._make_workbook(), "parts", "--restyle", "pre_restyle", "--year", "1998", "--json"]
        )
        self.assertEqual(code, 0)
        profile_label = json.loads(out)["profile"]
        self.assertIn("pre_restyle", profile_label)
        self.assertNotIn("Classic", profile_label)

    def _make_workbook(self) -> str:
        import tempfile

        self._tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_dir.cleanup)
        path = Path(self._tmp_dir.name) / "custom.xlsx"
        write_test_xlsx(path, sample_sheets())
        return str(path)

    def test_workbook_parts_and_guide_link_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            xlsx = Path(tmp) / "wb.xlsx"
            write_test_xlsx(xlsx, sample_sheets())

            code, out, _ = self._run(["--workbook", str(xlsx), "parts", "--json"])
            self.assertEqual(code, 0)
            self.assertIn("restyle_2", json.loads(out)["profile"])

            code_g, list_out, _ = self._run(["--workbook", str(xlsx), "guides", "--json"])
            self.assertEqual(code_g, 0)
            gid = json.loads(list_out)[0]["id"]

            code_b, body_out, _ = self._run(["--workbook", str(xlsx), "guide", "--id", gid])
            self.assertEqual(code_b, 0)
            self.assertIn("Шаги гайда своими словами.", body_out)
            self.assertIn("Материалы и источники", body_out)
            self.assertLess(
                body_out.index("Шаги гайда своими словами."),
                body_out.index("local.pdf#page=2"),
            )


if __name__ == "__main__":
    unittest.main()
