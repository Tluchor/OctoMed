"""Výpočetní pracovník: samostatný proces, který prohledává přidělené úkoly."""
import signal
import traceback
from collections import Counter

from .journal import Journal
from .protocol import FINISHED, WORKING

CHECK_EVERY = 500   # po kolika krocích se kontroluje pauza a konec


class Search:
    """Hledání do hloubky s návratem (backtracking) nad jedním zadáním."""

    def __init__(self, problem, shared, worker):
        self.problem, self.shared, self.worker = problem, shared, worker
        self.length = len(problem.slots)
        self.tally = [Counter() for _ in problem.slots]  # směna -> tým -> počet rozpisů
        self.pending = 0      # nalezené rozpisy, které ještě nejsou ve společném počítadle
        self.samples = []     # rozpisy k uložení
        self.nodes = 0
        self.stopped = False

    def med_run_task(self, prefix):
        """Najde všechny rozpisy začínající na `prefix` a vrátí jejich počet."""
        found = self._search(list(prefix))
        for slot, team in enumerate(prefix):
            self.tally[slot][team] += found
        self._check()
        return found

    def _search(self, schedule):
        if len(schedule) == self.length:
            return self._accept(schedule)
        self.nodes += 1
        if self.nodes % CHECK_EVERY == 0:
            self._check()
        slot, found = len(schedule), 0
        for team in self.problem.med_options(schedule):
            if self.stopped:
                break
            schedule.append(team)
            count = self._search(schedule)
            schedule.pop()                   # návrat: zkusí se další tým
            self.tally[slot][team] += count
            found += count
        return found

    def _accept(self, schedule):
        """Hotový rozpis. S limitem se hlásí hned, jinak po dávkách kvůli rychlosti."""
        self.pending += 1
        if self.shared.nocturnalCounter.value < self.shared.max_saved:
            self.samples.append(tuple(schedule))
        return self._flush() if self.shared.limit is not None else 1

    def _flush(self):
        if not self.pending:
            return 0
        accepted, to_save = self.shared.med_commit(self.pending)
        if to_save:
            self.shared.results.put(("rozpisy", self.worker, self.samples[:to_save]))
        self.shared.found[self.worker] += accepted
        self.pending, self.samples = 0, []
        return accepted

    def _check(self):
        self._flush()
        self.shared.nodes[self.worker] = self.nodes
        self.stopped = self.shared.med_checkpoint(self.worker)


def _stethoscope_worker(worker, problem, shared, log_folder):
    """Hlavní funkce procesu: bere úkoly z fronty, dokud nenarazí na None."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)   # Ctrl+C řeší jen hlavní proces
    try:
        journal = Journal(log_folder, f"_stethoscope_worker_{worker + 1}")
        journal.med_write("start_procesu")
        search = Search(problem, shared, worker)
        shared.state[worker] = WORKING
        search.stopped = shared.med_checkpoint(worker)
        while not search.stopped and (task := shared.tasks.get()) is not None:
            number, prefix = task
            shared.task[worker] = number
            journal.med_write("zacatek_ukolu", task=number)
            found = search.med_run_task(prefix)
            if not search.stopped:
                shared.tasks_done[worker] += 1
            journal.med_write("preruseny_ukol" if search.stopped else "hotovy_ukol",
                              task=number, found=found, nodes=search.nodes)
        shared.state[worker] = FINISHED
        journal.med_write("konec_procesu", sync=True, found=shared.found[worker])
        shared.results.put(("hotovo", worker, search.tally))
    except Exception:   # chyba nesmí zmizet: pošle se koordinátorovi, který výpočet ukončí
        shared.results.put(("chyba", worker, traceback.format_exc()))
