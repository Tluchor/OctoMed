"""Výpočetní pracovník: samostatný proces, který prohledává přidělené úkoly."""
import signal
from collections import Counter

from .journal import Journal
from .protocol import FINISHED, MAX_SAVED, WORKING

CHECK_EVERY = 500   # po kolika krocích se kontroluje pauza a konec


class Search:
    """Hledání do hloubky s návratem (backtracking) nad jedním zadáním."""

    def __init__(self, problem, shared, worker):
        self.problem, self.shared, self.worker = problem, shared, worker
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
        self.med_check()
        return found

    def med_check(self):
        """Nahlásí výsledky a zjistí, zda má hledání čekat nebo skončit."""
        self._flush()
        self.shared.nodes[self.worker] = self.nodes
        self.stopped = self.shared.med_checkpoint(self.worker)

    def _search(self, schedule):
        slot, found = len(schedule), 0
        if slot == len(self.problem.slots):
            return self._accept(schedule)
        self.nodes += 1
        if self.nodes % CHECK_EVERY == 0:
            self.med_check()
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
        if self.shared.nocturnalCounter.value < MAX_SAVED:
            self.samples.append(tuple(schedule))
        return 1 if self.shared.limit is None else self._flush()

    def _flush(self):
        if not self.pending:
            return 0
        accepted, to_save = self.shared.med_commit(self.pending)
        if to_save:
            self.shared.results.put(("rozpisy", self.samples[:to_save]))
        self.shared.found[self.worker] += accepted
        self.pending, self.samples = 0, []
        return accepted


def _stethoscope_worker(worker, problem, shared, log_folder):
    """Hlavní funkce procesu: bere úkoly z fronty, dokud nenarazí na None."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)   # Ctrl+C řeší jen hlavní proces
    journal = Journal(log_folder, f"_stethoscope_worker_{worker + 1}")
    try:
        journal.med_write("start procesu")
        search = Search(problem, shared, worker)
        shared.state[worker] = WORKING
        search.med_check()
        while not search.stopped and (task := shared.tasks.get()) is not None:
            number, prefix = task
            shared.task[worker] = number
            journal.med_write(f"začátek úkolu {number}")
            found = search.med_run_task(prefix)
            if not search.stopped:
                shared.tasks_done[worker] += 1
            journal.med_write(f"{'přerušen' if search.stopped else 'hotov'} úkol {number}, nalezeno {found}")
        shared.state[worker] = FINISHED
        journal.med_write("konec procesu")
        shared.results.put(("hotovo", search.tally))
    except Exception as error:   # chyba nesmí zmizet: zapíše se a koordinátor výpočet ukončí
        journal.med_write(f"CHYBA {error!r}")
        raise
