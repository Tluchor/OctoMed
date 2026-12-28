"""Pravidla, zadání a rozbor: vše v jednom procesu."""
import random
import unittest

from helpers import ONE_PER_DAY, REST, med_all_solutions, med_example, med_plan
from octomed.analysis import (med_brute_force, med_find_obstacles, med_find_warnings, med_verify)
from octomed.period import PlanError
from octomed.problem import med_build_problem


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
    def test_vo1_has_exactly_four_schedules(self):
        problem = med_example("VO1")
        self.assertEqual(len(set(med_all_solutions(problem))), 4)
        self.assertEqual(med_brute_force(problem), 4)

    def test_random_plans_match_brute_force(self):
        """Hledání musí najít přesně totéž co hrubá síla, i pro náhodné směsi pravidel."""
        rng, nonempty = random.Random(7), 0
        for case in range(150):
            names, count = ["A", "B", "C"], rng.choice([1, 1, 2])
            rules = [_random_rule(rng, names) for _ in range(rng.randint(1, 5))]
            problem = med_build_problem(med_plan(names, 3, rules, count, rng.choice(["2027-01-04", "2027-01-10"])))
            found = med_all_solutions(problem)
            with self.subTest(case=case, rules=rules):
                self.assertEqual(len(found), med_brute_force(problem))
                self.assertEqual(med_verify(problem, found), [])
                if med_find_obstacles(problem):
                    self.assertEqual(found, [])
            nonempty += bool(found)
        self.assertGreater(nonempty, 40)   # test nesmí projít jen díky neřešitelným zadáním

    def test_staffing_last_match_wins_and_requires_qualification(self):
        plan = med_plan(["A", "B", "C"], 7, [ONE_PER_DAY])
        plan["doctors"][0]["qualifications"] = ["interna"]
        plan["staffing"].append({"shift": "day", "min": 2, "max": 2, "require": {"interna": 1},
                                 "when": {"weekdays": ["so", "ne"]}})
        problem = med_build_problem(plan)
        self.assertEqual({team.bit_count() for team in problem.teams[0]}, {1})
        self.assertEqual(sorted(problem.med_team_names(team) for team in problem.teams[10]), [["A", "B"], ["A", "C"]])

    def test_group_of_qualified_doctors(self):
        plan = med_plan(["A", "B"], 1, [{"type": "unavailable", "doctors": ["@interna"]}])
        plan["doctors"][0]["qualifications"] = ["interna"]
        self.assertEqual(med_build_problem(plan).teams, [[2], [2]])

    def test_exception_last_monday(self):
        problem = med_example("O4V")
        barbora = [slot.week for slot in problem.slots if slot.weekday == "po" and slot.shift == "day"
                   and any(team & 2 for team in problem.teams[slot.index])]
        self.assertEqual(barbora, [4])

    def test_impossible_plan_is_explained(self):
        self.assertIn("pa 08.01.", med_find_obstacles(med_example("R5X"))[0])
        busy = {"type": "count", "doctors": ["*"], "max": 2, "per": "week"}
        self.assertIn("1. týden", med_find_obstacles(med_build_problem(med_plan("ABCDE", 7, [busy])))[0])
        rest = med_plan("AB", 2, [ONE_PER_DAY, REST, {"type": "unavailable", "doctors": ["B"], "when": {"days": [2]},
                                                      "shift": "day"},
                                  {"type": "unavailable", "doctors": ["B"], "when": {"days": [1]}, "shift": "night"}])
        self.assertIn("nelze obsadit", med_find_obstacles(med_build_problem(rest))[0])

    def test_solvable_examples_have_no_obstacle(self):
        for name in ("VO1", "VT2", "VU3", "O4V"):
            self.assertEqual(med_find_obstacles(med_example(name)), [])

    def test_preferred_teams_are_tried_first(self):
        problem = med_build_problem(med_plan("ABC", 1, [{"type": "prefer", "doctors": ["C"], "shift": "night"}]))
        self.assertEqual(problem.teams[1][0], 4)
        self.assertNotEqual(problem.teams[0][0], 4)

    def test_ethical_warnings(self):
        self.assertIn("24 hodin", med_find_warnings(med_example("VO1"))[0])
        self.assertEqual(med_find_warnings(med_example("VT2")),
                         ["Žádné pravidlo neomezuje práci bez dne volna: Adam, Barbora, Cyril, David"])
        rules = [ONE_PER_DAY, REST, {"type": "consecutive", "doctors": ["*"], "max": 5}]
        self.assertEqual(med_find_warnings(med_build_problem(med_plan("ABCD", 14, rules))), [])

    def test_verify_detects_wrong_schedule(self):
        problem = med_example("VO1")
        self.assertEqual(len(med_verify(problem, [(1, 1, 1, 2), (1, 2, 1, 2), (1, 2, 1, 2)])), 2)

    def test_bad_plans_are_rejected(self):
        bad = [{"type": "neznam", "doctors": ["A"]}, {"type": "unavailable", "doctors": ["Zuzana"]},
               {"type": "unavailable", "doctors": []}, {"type": "unavailable"},
               {"type": "unavailable", "doctors": ["A"], "when": {"weekdays": ["pondeli"]}},
               {"type": "unavailable", "doctors": ["A"], "wen": {}},
               {"type": "count", "doctors": ["A"], "min": 3, "max": 2, "per": "week"},
               {"type": "count", "doctors": ["A"], "max": 2, "per": "rok"},
               {"type": "count", "doctors": ["A"], "max": 2, "per": "week", "when": {"weeks": [9]}},
               {"type": "consecutive", "doctors": ["A"], "max": 0}, "text", {"type": ["count"]}]
        for rule in bad:
            with self.subTest(rule=rule), self.assertRaises(PlanError):
                med_build_problem(med_plan(["A", "B"], 2, [rule]))
        for change in ({"days": 0}, {"start_date": "4.1.2027"}, {"doctors": []}, {"staffing": 5},
                       {"doctors": [{"name": "A"}, {"name": "A"}]}, {"staffing": [{"shift": "day"}]}):
            with self.subTest(change=change), self.assertRaises(PlanError):
                med_build_problem({**med_plan(["A", "B"], 2), **change})


if __name__ == "__main__":
    unittest.main()
