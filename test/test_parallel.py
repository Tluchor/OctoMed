"""Paralelní výpočet: skutečné procesy, pauza, limity a havárie."""
import tempfile
import time
import unittest

from helpers import ONE_PER_DAY, Run, med_all_solutions, med_example, med_is_valid, med_plan
from octomed.hospital_octopus import DONE, FAILED, PAUSED
from octomed.journal import med_read_run
from octomed.problem import Problem


class ParallelTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.calculation = Run(folder.name)
        self.addCleanup(self.calculation.octopus.med_quit)

    def test_all_solutions_without_duplicates(self):
        plan = med_plan("ABC", 3, [ONE_PER_DAY])
        octopus = self.calculation.med_start(plan)
        self.assertEqual(self.calculation.med_wait(), 6 ** 3)      # 3 * 2 možností za den, 3 dny
        self.assertEqual(sorted(octopus.schedules), sorted(med_all_solutions(Problem(plan))))
        self.assertTrue(octopus.med_is_complete())

    def test_process_count_does_not_change_result(self):
        results = []
        for processes in (1, 4):
            octopus = self.calculation.med_start(med_plan("ABCD", 5, [ONE_PER_DAY]), processes=processes)
            results.append((self.calculation.med_wait(), octopus.tally))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][0], 12 ** 5)

    def test_limit_is_exact_and_schedules_are_valid(self):
        for name, limit in (("VU3", 1), ("VU3", 777), ("O4V", 10), ("VZOR", 10)):
            octopus = self.calculation.med_start(med_example(name), mode="LIMIT", limit=limit)
            self.assertEqual(self.calculation.med_wait(), limit)
            self.assertEqual(len(set(octopus.schedules)), limit)
            self.assertEqual(sum(octopus.tally[0].values()), limit)
            problem = octopus.problem
            for schedule in octopus.schedules:
                teams = [set(problem.med_team_names(team).split(", ")) for team in schedule]
                self.assertTrue(med_is_valid(med_example(name), problem.slots, teams))

    def test_limit_above_solution_count(self):
        octopus = self.calculation.med_start(med_example("VO1"), mode="LIMIT", limit=100)
        self.assertEqual(self.calculation.med_wait(), 4)
        self.assertTrue(octopus.med_is_complete())

    def test_timeout_does_not_count_pause(self):
        octopus = self.calculation.med_start(med_example("VU3"), mode="TIMEOUT", timeout=2)
        time.sleep(1)
        octopus.med_pause()
        time.sleep(2)
        self.assertEqual(octopus.state, PAUSED)
        octopus.med_resume()
        self.calculation.med_wait(10)
        self.assertEqual((octopus.state, octopus.med_is_complete()), (DONE, False))
        self.assertAlmostEqual(octopus.elapsed, 2, delta=0.7)

    def test_pause_really_stops_workers(self):
        octopus = self.calculation.med_start(med_example("VU3"))
        time.sleep(1.5)
        self.assertTrue(octopus.med_pause())
        time.sleep(0.5)
        before = sum(octopus.shared.nodes)
        time.sleep(0.7)
        self.assertEqual(sum(octopus.shared.nodes), before)
        self.assertIn("pauza", octopus.dem_status())
        self.assertTrue(octopus.med_resume())
        time.sleep(0.7)
        self.assertGreater(sum(octopus.shared.nodes), before)
        octopus.med_pause()
        octopus.med_stop()                                  # zastavit jde i z pauzy
        self.assertEqual(sum(octopus.tally[0].values()), octopus.shared.nocturnalCounter.value)

    def test_killed_worker_does_not_freeze_application(self):
        octopus = self.calculation.med_start(med_example("VU3"))
        time.sleep(1.5)
        octopus.workers[0].terminate()
        self.calculation.med_wait(10)
        self.assertEqual(octopus.state, FAILED)
        for worker in octopus.workers:
            worker.join(5)
            self.assertFalse(worker.is_alive())
        self.calculation.med_start(med_example("VO1"))      # po poruše jde počítat znovu
        self.assertEqual(self.calculation.med_wait(), 4)

    def test_quit_is_immediate(self):
        octopus = self.calculation.med_start(med_example("VU3"))
        time.sleep(1)
        start = time.monotonic()
        octopus.med_quit()
        for worker in octopus.workers:
            worker.join(5)
        self.assertLess(time.monotonic() - start, 2)

    def test_journal_describes_every_task(self):
        octopus = self.calculation.med_start(med_example("VO1"))
        self.calculation.med_wait()
        lines = med_read_run(next(octopus.log_folder.iterdir()))
        self.assertEqual(sum("hotov úkol" in line for line in lines), 4)
        self.assertIn("konec výpočtu", lines[-1])


if __name__ == "__main__":
    unittest.main()
