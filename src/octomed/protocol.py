"""Vše, co procesy sdílejí, a pravidla, jak na to smějí sahat."""
import multiprocessing
from ctypes import c_ulonglong

STARTING, WORKING, PAUSED, FINISHED = range(4)   # činnost pracovníka
MAX_SAVED = 1000   # kolik rozpisů se nejvýše uloží k zobrazení; počítají se všechny


# ===== Parallel Hippocrates Protocol =====
# 1. Práce se rozdělí na úkoly = různé začátky rozpisu. Každý úkol je ve frontě jednou,
#    a proto dva procesy nikdy nehledají totéž.
# 2. Společné počítadlo se mění jen se zámkem `lock`. Proces nikdy nedrží dva zámky
#    zároveň a uvnitř zámku na nic nečeká, takže nemůže vzniknout deadlock.
# 3. Do polí se stavem zapisuje každý pracovník jen na své místo, proto zámek nepotřebují.
# 4. Událost `running` řídí pauzu (shozená = čekej), událost `stop` ukončení.
class SharedState:
    def __init__(self, workers, limit):
        self.tasks = multiprocessing.Queue()     # koordinátor -> pracovníci
        self.results = multiprocessing.Queue()   # pracovníci -> koordinátor
        self.running = multiprocessing.Event()
        self.stop = multiprocessing.Event()
        self.lock = multiprocessing.Lock()
        self.nocturnalCounter = multiprocessing.RawValue(c_ulonglong, 0)  # nalezené rozpisy
        self.limit = limit                       # None = bez omezení počtu
        self.state = multiprocessing.RawArray("i", workers)
        self.task = multiprocessing.RawArray(c_ulonglong, workers)        # číslo úkolu
        self.tasks_done = multiprocessing.RawArray(c_ulonglong, workers)
        self.nodes = multiprocessing.RawArray(c_ulonglong, workers)       # kroky hledání
        self.found = multiprocessing.RawArray(c_ulonglong, workers)
        self.running.set()

    def med_commit(self, count):
        """Přičte nalezené rozpisy. Vrátí (počet uznaných, kolik z nich se má uložit)."""
        with self.lock:
            before = self.nocturnalCounter.value
            accepted = count if self.limit is None else min(count, self.limit - before)
            self.nocturnalCounter.value = before + accepted
        if self.limit is not None and before + accepted >= self.limit:
            self.stop.set()
        return accepted, max(0, min(accepted, MAX_SAVED - before))

    def med_checkpoint(self, worker):
        """Místo, kde pracovník poslechne pauzu a konec. Vrátí True, když má skončit."""
        if not self.running.is_set():
            self.state[worker] = PAUSED
            # Čeká se po půl sekundě, aby si proces všiml i násilně ukončené aplikace.
            while not self.stop.is_set() and _parent_lives() and not self.running.wait(timeout=0.5):
                pass
            self.state[worker] = WORKING
        return self.stop.is_set() or not _parent_lives()


def _parent_lives():
    parent = multiprocessing.parent_process()
    return parent is None or parent.is_alive()
