"""Formulář, nastavení a výstupy pro uživatele."""
import contextlib
import io
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from helpers import med_all_solutions, med_example
from octomed import plan_form
from octomed.period import PlanError
from octomed.problem import med_build_problem, med_load_plan
from octomed.report import med_certainty, med_export_csv, med_format_doctor, med_format_schedule
from octomed.settings import Settings, med_load_settings, med_save_settings


def _with_answers(function, *arguments, answers):
    with patch("builtins.input", side_effect=answers), contextlib.redirect_stdout(io.StringIO()):
        return function(*arguments)


class InterfaceTest(unittest.TestCase):
    def test_new_plan_from_form(self):
        plan = _with_answers(plan_form.med_new_plan, answers=[
            "Zkouška", "2027-01-04", "7", "Adam (chirurgie); Eva", "1", "1", "a", "a",
            "1", "1", "adam", "n", "po,Út", "", "", "a", "", "", "2", "a",   # nemůže v noci po+út kromě 2. dne
            ""])
        self.assertEqual(plan["rules"][2], {
            "type": "unavailable", "doctors": ["Adam"], "shift": "night",
            "when": {"weekdays": ["po", "ut"], "except": {"days": [2]}}})
        self.assertEqual(len(med_build_problem(plan).slots), 14)

    def test_invalid_edit_keeps_plan(self):
        plan = {"name": "x", "start_date": "2027-01-04", "days": 1, "doctors": [{"name": "A"}],
                "staffing": [{"shift": "any", "min": 1, "max": 1}], "rules": []}
        changed = _with_answers(plan_form.med_edit_plan, plan,
                                answers=["1", "1", "Neznámý", "", "", "", "", "", "2", "5", ""])
        self.assertEqual(changed, plan)

    def test_number_ranges(self):
        self.assertEqual(plan_form._parse_numbers("1, 3-5"), [1, 3, 4, 5])
        for text in ("5-3", "a", "0", "1-9999999"):
            with self.assertRaises(ValueError):
                plan_form._parse_numbers(text)

    def test_doctor_overview_and_certainty(self):
        problem = med_example("VO1")
        schedules = med_all_solutions(problem)
        tally = [Counter(schedule[slot] for schedule in schedules) for slot in range(4)]
        self.assertEqual(med_certainty(tally, 0, 1), 0.5)
        self.assertEqual(med_certainty([Counter()], 0, 1), 0.0)
        text = med_format_doctor(problem, schedules[0], [Counter({1: 4})] * 4, 1, True)
        self.assertIn("slouží vždy", text)
        self.assertNotIn("slouží vždy", med_format_doctor(problem, schedules[0], [Counter({1: 4})] * 4, 1, False))

    def test_schedule_outputs(self):
        problem = med_example("VO1")
        self.assertIn("po 04.01.2027 Adam", med_format_schedule(problem, (1, 2, 1, 2), 1))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a" / "x.csv"
            med_export_csv(path, problem, [(1, 2, 1, 2)])
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(lines[1], "1;2027-01-04;po;denní;Adam")
        self.assertEqual(len(lines), 5)

    def test_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            self.assertEqual(med_load_settings(path), Settings())
            med_save_settings(path, Settings(processes=4))
            self.assertEqual(med_load_settings(path).med_process_count(), 4)
            for wrong in ({"processes": 0}, {"PEN_GUINE_MODE": "x"}, {"limit": "5"}, {"nic": 1},
                          {"timeout_seconds": float("nan")}):
                path.write_text(json.dumps(wrong), encoding="utf-8")
                with self.assertRaises(PlanError):
                    med_load_settings(path)
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(PlanError):
                med_load_plan(path)


if __name__ == "__main__":
    unittest.main()
