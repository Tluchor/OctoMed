"""Paralelní výpočet: skutečné procesy, pauza, limity a havárie."""
import tempfile
import time
import unittest

from helpers import ONE_PER_DAY, Run, med_all_solutions, med_example, med_plan
from octomed.analysis import med_verify
from octomed.hospital_octopus import DONE, FAILED, PAUSED, STOPPED
from octomed.journal import med_list_runs, med_read_run, med_run_ended
from octomed.problem import med_build_problem

ALL = {"PEN_GUINE_MODE": "BEZ OMEZENI"}


class ParallelTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.run_ = Run(folder.name)
        self.addCleanup(self.run_.octopus.med_quit)

    def test_all_solutions_without_duplicates(self):
        problem = med_build_problem(med_plan("ABC", 4, [ONE_PER_DAY]))
        octopus = self.run_.med_start(problem, **ALL, max_saved=5000)
        self.assertEqual(self.run_.med_wait(), 6 ** 4)      # 3 * 2 možností za den, 4 dny
        self.assertEqual(set(octopus.schedules), set(med_all_solutions(problem)))
        self.assertEqual(len(octopus.schedules), 6 ** 4)
        self.assertEqual(sum(octopus.tally[0].values()), 6 ** 4)
        self.assertTrue(octopus.med_is_complete())

    def test_process_count_does_not_change_result(self):
        problem = med_build_problem(med_plan("ABCD", 5, [ONE_PER_DAY]))
        results = []
        for processes in (1, 4):
            octopus = self.run_.med_start(problem, **ALL, processes=processes)
            results.append((self.run_.med_wait(), octopus.tally))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][0], 12 ** 5)

    def test_limit_is_exact(self):
        problem = med_example("VU3")
        for limit in (1, 10, 777):
            octopus = self.run_.med_start(problem, limit=limit)
            self.assertEqual(self.run_.med_wait(), limit)
            self.assertEqual(len(octopus.schedules), limit)
            self.assertEqual(med_verify(problem, octopus.schedules), [])
            self.assertEqual(sum(octopus.tally[0].values()), limit)
            self.assertEqual(octopus.state, DONE)

    def test_limit_above_solution_count(self):
        octopus = self.run_.med_start(med_example("VO1"), limit=100)
        self.assertEqual(self.run_.med_wait(), 4)
        self.assertTrue(octopus.med_is_complete())

    def test_timeout_stops_and_ignores_pause(self):
        octopus = self.run_.med_start(med_example("VU3"), PEN_GUINE_MODE="TIMEOUT", timeout_seconds=2)
        time.sleep(1)
        octopus.med_pause()
        time.sleep(2)
        self.assertEqual(octopus.state, PAUSED)             # během pauzy čas neběží
        octopus.med_resume()
        self.run_.med_wait(10)
        self.assertEqual(octopus.state, STOPPED)
        self.assertAlmostEqual(octopus.elapsed, 2, delta=0.7)

    def test_pause_really_stops_workers(self):
        octopus = self.run_.med_start(med_example("VU3"), **ALL)
        time.sleep(1.5)
        self.assertTrue(octopus.med_pause())
        time.sleep(0.5)
        before = octopus.dem_snapshot()
        time.sleep(0.7)
        after = octopus.dem_snapshot()
        self.assertGreater(before["nodes"], 0)
        self.assertEqual((before["nodes"], before["found"]), (after["nodes"], after["found"]))
        self.assertTrue(octopus.med_resume())
        time.sleep(0.7)
        self.assertGreater(octopus.dem_snapshot()["nodes"], after["nodes"])
        octopus.med_pause()
        octopus.med_stop()                                  # zastavit jde i z pauzy
        self.assertEqual(octopus.state, STOPPED)
        self.assertEqual(sum(octopus.tally[0].values()), octopus.shared.nocturnalCounter.value)

    def test_killed_worker_does_not_freeze_application(self):
        octopus = self.run_.med_start(med_example("VU3"), **ALL)
        time.sleep(1.5)
        octopus.workers[0].terminate()
        self.run_.med_wait(10)
        self.assertEqual(octopus.state, FAILED)
        for worker in octopus.workers:
            worker.join(5)
            self.assertFalse(worker.is_alive())
        self.run_.med_start(med_example("VO1"), **ALL)      # po poruše jde počítat znovu
        self.assertEqual(self.run_.med_wait(), 4)

    def test_quit_is_immediate(self):
        octopus = self.run_.med_start(med_example("VU3"), **ALL)
        time.sleep(1)
        start = time.monotonic()
        octopus.med_quit()
        for worker in octopus.workers:
            worker.join(5)
        self.assertLess(time.monotonic() - start, 2)
        self.assertFalse(any(worker.is_alive() for worker in octopus.workers))

    def test_journal_survives_damaged_line(self):
        self.run_.med_start(med_example("VO1"), **ALL)
        self.run_.med_wait()
        folder = med_list_runs(self.run_.octopus.log_folder)[0]
        with open(folder / "_stethoscope_worker_1.jsonl", "a", encoding="utf-8") as file:
            file.write('{"time": "2027-01-0')               # jako při výpadku proudu
        records = med_read_run(folder)
        self.assertTrue(med_run_ended(records))
        self.assertEqual(sum(r["event"] == "hotovy_ukol" for r in records), 4)


if __name__ == "__main__":
    unittest.main()
