"""Pravidla, zadání a nastavení: vše v jednom procesu."""
import random
import unittest

from helpers import ONE_PER_DAY, REST, med_all_solutions, med_brute_force, med_example, med_plan
from octomed.period import PlanError
from octomed.problem import Problem
from octomed.settings import ROOT, med_load_json, med_load_settings


def _random_rule(rng, names):
    one, two = rng.sample(names, 2)
    when = rng.choice([{}, {"weekdays": ["po", "ut"]}, {"days": [2]}, {"except": {"days": [1]}}])
    shift = rng.choice(["any", "day", "night"])
    return rng.choice([
        ONE_PER_DAY, REST,
        {"type": "sequence", "doctors": [one], "first": "day", "then": "any", "days": 2},
        {"type": "unavailable", "doctors": [one], "shift": shift, "when": when},
        {"type": "count", "doctors": [one, two], "min": rng.randint(0, 2), "max": rng.randint(2, 4), "per": "period"},
        {"type": "count", "doctors": [one], "min": 1, "per": "week", "shift": shift, "when": when},
        {"type": "count", "doctors": ["*"], "max": 1, "per": "week", "shift": "night"},
        {"type": "consecutive", "doctors": ["*"], "max": rng.randint(1, 2), "shift": shift},
        {"type": "never_together", "doctors": [one, two], "when": when},
        {"type": "only_with", "doctors": [one], "partners": [two], "shift": shift},
        {"type": "prefer", "doctors": [one], "shift": "night"}])


class RulesTest(unittest.TestCase):
    def test_random_plans_match_brute_force(self):
        """Hledání musí najít přesně totéž co hrubá síla, i pro náhodné směsi pravidel."""
        rng, solvable = random.Random(7), 0
        for case in range(150):
            names, count = ["A", "B", "C"], rng.choice([1, 1, 2])
            rules = [_random_rule(rng, names) for _ in range(rng.randint(1, 5))]
            plan = med_plan(names, 3, rules, count, rng.choice(["2027-01-04", "2027-01-10"]))
            problem = Problem(plan)
            found = [tuple(problem.med_team_names(team) for team in s) for s in med_all_solutions(problem)]
            expected = [tuple(", ".join(sorted(team)) for team in s) for s in med_brute_force(plan, problem.slots)]
            with self.subTest(case=case, rules=rules):
                self.assertEqual(sorted(found), sorted(expected))
                if problem.med_find_obstacle():
                    self.assertEqual(found, [])
            solvable += bool(found)
        self.assertGreater(solvable, 40)   # test nesmí projít jen díky neřešitelným zadáním

    def test_staffing_exception_and_qualification(self):
        plan = med_plan(["A", "B", "C"], 7, [ONE_PER_DAY])
        plan["doctors"][0]["qualifications"] = ["interna"]
        plan["staffing"].append({"shift": "day", "min": 2, "max": 2, "require": {"interna": 1},
                                 "when": {"weekdays": ["so", "ne"]}})
        problem = Problem(plan)
        self.assertEqual({team.bit_count() for team in problem.teams[0]}, {1})
        self.assertEqual(sorted(map(problem.med_team_names, problem.teams[10])), ["A, B", "A, C"])

    def test_last_monday_exception(self):
        problem = Problem(med_example("O4V"))
        weeks = [slot.week for slot in problem.slots if slot.weekday == "po" and slot.shift == "day"
                 and any(team & 2 for team in problem.teams[slot.index])]
        self.assertEqual(weeks, [4])

    def test_preferred_teams_are_tried_first(self):
        problem = Problem(med_plan("ABC", 1, [{"type": "prefer", "doctors": ["C"], "shift": "night"}]))
        self.assertEqual(problem.teams[1][0], 4)

    def test_obstacles(self):
        self.assertIn("pa 08.01.", Problem(med_example("R5X")).med_find_obstacle())
        busy = {"type": "count", "doctors": ["*"], "max": 2, "per": "week"}
        self.assertIn("1. týden", Problem(med_plan("ABCDE", 7, [busy])).med_find_obstacle())
        rest = med_plan("AB", 2, [REST, {"type": "unavailable", "doctors": ["B"]}])
        self.assertIn("nelze obsadit", Problem(rest).med_find_obstacle())
        for name in ("VO1", "VT2", "VU3", "O4V", "VZOR"):
            self.assertIsNone(Problem(med_example(name)).med_find_obstacle())

    def test_mistakes_in_plan_are_rejected(self):
        for rule in ({"type": "neznam", "doctors": ["A"]}, {"type": "unavailable", "doctors": ["Zuzana"]},
                     {"type": "unavailable", "doctors": ["A"], "when": {"weekdays": ["pondeli"]}},
                     {"type": "unavailable", "doctors": ["A"], "wen": {}},
                     {"type": "count", "doctors": ["A"], "max": "2", "per": "week"},
                     {"type": "count", "doctors": ["A"], "max": 2, "per": "rok"}):
            with self.subTest(rule=rule), self.assertRaises(PlanError):
                Problem(med_plan(["A", "B"], 2, [rule]))

    def test_settings(self):
        good = med_load_json(ROOT / "config" / "settings.json")
        self.assertGreaterEqual(med_load_settings(good)["processes"], 1)
        for wrong in ({"processes": 0}, {"PEN_GUINE_MODE": "x"}, {"limit": 0}, {"timeout_seconds": 0}):
            with self.subTest(wrong=wrong), self.assertRaises(PlanError):
                med_load_settings({**good, **wrong})


if __name__ == "__main__":
    unittest.main()
