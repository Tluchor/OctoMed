"""Koordinátor výpočtu: rozdělí práci, spustí pracovníky, hlídá je a sbírá výsledky."""
import multiprocessing
import os
import queue
import threading
import time
from collections import Counter
from datetime import datetime

from .journal import Journal
from .protocol import SharedState
from .worker import _stethoscope_worker

READY, RUNNING, PAUSED, DONE, FAILED, QUIT = (
    "připraveno", "běží", "pozastaveno", "skončeno", "chyba", "ukončeno")
WORKER_STATES = ("startuje", "počítá", "pauza", "hotovo")
TASKS_PER_PROCESS = 50   # víc menších úkolů = rovnoměrnější rozdělení práce


class hospitalOctopus:   # název určuje zadání, proto nezačíná velkým písmenem
    def __init__(self, log_folder, on_finish):
        self.log_folder = log_folder
        self.on_finish = on_finish      # funkce, která se zavolá po skončení výpočtu
        self.state = READY
        self.guard = threading.Lock()   # stav mění konzole i hlídací vlákno
        self.workers, self.schedules = [], []

    # ----- ovládání (volá konzole z hlavního vlákna) -----

    def med_start(self, problem, settings):
        """Připraví nový běh a spustí pracovníky i hlídací vlákno."""
        self.problem = problem
        self.timeout = settings["timeout_seconds"] if settings["PEN_GUINE_MODE"] == "TIMEOUT" else None
        limit = settings["limit"] if settings["PEN_GUINE_MODE"] == "LIMIT" else None
        self.schedules, self.tally = [], [Counter() for _ in problem.slots]
        self.reason, self.elapsed = "", 0.0
        self.obstacle = problem.med_find_obstacle()
        tasks = [] if self.obstacle else self._split(settings["processes"] * TASKS_PER_PROCESS)
        self.task_count = len(tasks)
        count = min(settings["processes"], len(tasks))   # víc pracovníků by nemělo co dělat
        self.shared = SharedState(count, limit)
        for number, prefix in enumerate(tasks, 1):
            self.shared.tasks.put((number, prefix))
        for _ in range(count):
            self.shared.tasks.put(None)          # značka "práce došla" pro každého pracovníka
        self.shared.tasks.cancel_join_thread()   # nepřečtené úkoly nesmí zdržet ukončení
        folder = self.log_folder / f"{datetime.now():%Y-%m-%d_%H-%M-%S-%f}_{os.getpid()}"
        folder.mkdir(parents=True)
        self.journal = Journal(folder, "hospitalOctopus")
        self.journal.med_write(f"začátek výpočtu, procesů {count}, úkolů {len(tasks)}, {settings}")
        self.workers = [multiprocessing.Process(
            target=_stethoscope_worker, name=f"_stethoscope_worker_{index + 1}", daemon=True,
            args=(index, problem, self.shared, folder)) for index in range(count)]
        self.state = RUNNING
        for worker in self.workers:
            worker.start()
        self.monitor = threading.Thread(target=self._watch, daemon=True)
        self.monitor.start()

    def med_pause(self):
        return self._switch(RUNNING, PAUSED, lambda: self.shared.running.clear())

    def med_resume(self):
        return self._switch(PAUSED, RUNNING, lambda: self.shared.running.set())

    def med_stop(self):
        """Zastaví výpočet a počká, až pracovníci skončí."""
        if self.state in (RUNNING, PAUSED):
            self._ask_to_stop("zastaveno uživatelem")
            self.monitor.join()

    def med_quit(self):
        """Okamžitý konec: na pracovníky se nečeká."""
        with self.guard:
            if self.state in (RUNNING, PAUSED):
                self.journal.med_write("konec výpočtu: aplikace ukončena uživatelem")
            self.state = QUIT
        for worker in self.workers:
            worker.terminate()

    # ----- informace o průběhu -----

    def dem_status(self):
        """Stav celého výpočtu a tabulka činnosti pracovníků."""
        if self.state == READY:
            return "Stav: připraveno, výpočet ještě nebyl spuštěn."
        shared = self.shared
        lines = [f"Stav: {self.state} | čas výpočtu: {self.elapsed:.1f} s",
                 f"Nalezeno rozpisů: {shared.nocturnalCounter.value} | "
                 f"hotové úkoly: {sum(shared.tasks_done)} z {self.task_count}",
                 f"{'pracovník':<24}{'PID':>7}  {'činnost':<9}{'úkol':>7}{'hotovo':>8}{'kroků':>12}{'nalezeno':>13}"]
        return "\n".join(lines + [self.dem_worker(index) for index in range(len(self.workers))])

    def dem_worker(self, index):
        """Jeden řádek tabulky."""
        shared, process = self.shared, self.workers[index]
        return (f"{process.name:<24}{process.pid:>7}  {WORKER_STATES[shared.state[index]]:<9}"
                f"{shared.task[index]:>7}{shared.tasks_done[index]:>8}"
                f"{shared.nodes[index]:>12}{shared.found[index]:>13}")

    def med_is_complete(self):
        """True = prošly se všechny možnosti, počet rozpisů je tedy konečný."""
        return self.state == DONE and sum(self.shared.tasks_done) == self.task_count

    # ----- vnitřní části -----

    def _split(self, target):
        """Prodlužuje začátky rozpisu směnu po směně, dokud jich není dost pro všechny."""
        prefixes = [()]
        for _ in self.problem.slots:
            if len(prefixes) >= target:
                break
            prefixes = [prefix + (team,) for prefix in prefixes
                        for team in self.problem.med_options(prefix)]
        return prefixes

    def _switch(self, before, after, action):
        """Změní stav, jen když je výpočet ve stavu `before`. Vrátí, zda se to stalo."""
        with self.guard:
            if self.state != before:
                return False
            action()
            self.state = after
            self.journal.med_write(after)
            return True

    def _ask_to_stop(self, reason):
        self.reason = reason
        self.shared.stop.set()
        self.shared.running.set()    # probudí i pozastavené pracovníky

    def _watch(self):
        """Hlídací vlákno: přijímá zprávy, měří čas a pozná havarovaného pracovníka."""
        remaining, last, state = len(self.workers), time.monotonic(), DONE
        while remaining:
            try:
                kind, data = self.shared.results.get(timeout=0.05)
                if kind == "rozpisy":
                    self.schedules += data
                else:                            # "hotovo": pracovník posílá své počty
                    remaining -= 1
                    for total, part in zip(self.tally, data):
                        total.update(part)
            except queue.Empty:
                if any(worker.exitcode for worker in self.workers):   # kód jiný než 0 = pád
                    # Mrtvý proces mohl držet zámek, ostatní by se zasekli. Proto končí všichni.
                    for worker in self.workers:
                        worker.terminate()
                    state, self.reason = FAILED, "výpočetní proces havaroval, použijte restart"
                    break
            now = time.monotonic()
            if self.state == RUNNING:            # doba pauzy se do času nepočítá
                self.elapsed += now - last
            last = now
            if self.timeout and self.elapsed >= self.timeout and not self.shared.stop.is_set():
                self._ask_to_stop("vypršel časový limit")
        with self.guard:
            if self.state == QUIT:               # pracovníky ukončil med_quit, není to porucha
                return
            self.state = state
            if self.med_is_complete():
                self.reason = "prohledány všechny možnosti"
            self.reason = self.reason or "nalezen požadovaný počet rozpisů"
            self.journal.med_write(f"konec výpočtu: {self.reason}, "
                                   f"nalezeno {self.shared.nocturnalCounter.value}")
            self.journal.file.close()
        self.on_finish()
