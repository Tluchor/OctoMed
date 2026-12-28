"""Koordinátor výpočtu: rozdělí práci, spustí pracovníky, hlídá je a sbírá výsledky."""
import multiprocessing
import os
import queue
import threading
import time
from collections import Counter
from datetime import datetime

from .analysis import med_find_obstacles
from .journal import Journal
from .protocol import SharedState
from .worker import _stethoscope_worker

READY, RUNNING, PAUSED, DONE, STOPPED, FAILED = (
    "připraveno", "běží", "pozastaveno", "dokončeno", "ukončeno předčasně", "chyba")
ACTIVE = (RUNNING, PAUSED)


class hospitalOctopus:   # název určuje zadání, proto nezačíná velkým písmenem
    def __init__(self, log_folder, on_finish):
        self.log_folder = log_folder
        self.on_finish = on_finish   # funkce, která se zavolá po skončení výpočtu
        self.state = READY
        self.workers, self.monitor, self.shared = [], None, None
        self.guard = threading.Lock()   # stav mění konzole i hlídací vlákno
        self.quitting = False

    # ----- ovládání (volá konzole z hlavního vlákna) -----

    def med_start(self, problem, settings):
        """Připraví nový běh a spustí pracovníky i hlídací vlákno."""
        self.problem = problem
        self.mode = settings.PEN_GUINE_MODE
        self.timeout = settings.timeout_seconds if self.mode == "TIMEOUT" else None
        self.schedules, self.tally = [], [Counter() for _ in problem.slots]
        self.reason, self.error, self.elapsed = "", "", 0.0
        self.run_id = f"{datetime.now():%Y-%m-%d_%H-%M-%S-%f}_{os.getpid()}"
        folder = self.log_folder / self.run_id
        folder.mkdir(parents=True)
        self.journal = Journal(folder, "hospitalOctopus")
        self.obstacles = med_find_obstacles(problem)
        count = settings.med_process_count()
        tasks = [] if self.obstacles else self._split(count * settings.tasks_per_process)
        self.task_count = len(tasks)
        count = min(count, len(tasks))   # víc pracovníků než úkolů by nemělo co dělat
        self.shared = SharedState(count, settings.limit if self.mode == "LIMIT" else None,
                                  settings.max_saved)
        for number, prefix in enumerate(tasks, 1):
            self.shared.tasks.put((number, prefix))
        for _ in range(count):
            self.shared.tasks.put(None)  # značka "práce došla" pro každého pracovníka
        self.shared.tasks.cancel_join_thread()   # nepřečtené úkoly nesmí zdržet ukončení
        self.journal.med_write("zacatek_vypoctu", sync=True, plan=problem.name, processes=count,
                               tasks=len(tasks), mode=settings.med_describe_mode())
        self.workers = [multiprocessing.Process(
            target=_stethoscope_worker, name=f"_stethoscope_worker_{index + 1}", daemon=True,
            args=(index, problem, self.shared, folder)) for index in range(count)]
        self.state = RUNNING
        for worker in self.workers:
            worker.start()
        self.monitor = threading.Thread(target=self._watch, name="hlidac", daemon=True)
        self.monitor.start()

    def med_pause(self):
        with self.guard:
            if self.state != RUNNING:
                return False
            self.shared.running.clear()
            self.state = PAUSED
            self.journal.med_write("pauza", sync=True)
            return True

    def med_resume(self):
        with self.guard:
            if self.state != PAUSED:
                return False
            self.journal.med_write("pokracovani", sync=True)
            self.state = RUNNING
            self.shared.running.set()
            return True

    def med_stop(self, reason="zastaveno uživatelem"):
        """Zastaví výpočet, ale ponechá dosavadní výsledky."""
        if self.state in ACTIVE:
            self._ask_to_stop(reason)
        if self.monitor:
            self.monitor.join()

    def med_quit(self):
        """Okamžitý konec: na pracovníky se nečeká."""
        self.quitting = True
        with self.guard:
            if self.state in ACTIVE:
                self.journal.med_write("konec_vypoctu", sync=True, reason="aplikace ukončena uživatelem",
                                       found=self.shared.nocturnalCounter.value)
        for worker in self.workers:
            worker.terminate()

    # ----- informace o průběhu -----

    def dem_snapshot(self):
        """Aktuální čísla celého výpočtu i každého pracovníka."""
        shared = self.shared
        return {"state": self.state, "plan": self.problem.name, "elapsed": self.elapsed,
                "found": shared.nocturnalCounter.value, "tasks": self.task_count,
                "tasks_done": sum(shared.tasks_done), "nodes": sum(shared.nodes),
                "workers": [self.dem_worker(index) for index in range(len(self.workers))]}

    def dem_worker(self, index):
        shared, process = self.shared, self.workers[index]
        return {"name": process.name, "pid": process.pid, "alive": process.is_alive(),
                "state": shared.state[index], "task": shared.task[index],
                "tasks_done": shared.tasks_done[index], "nodes": shared.nodes[index],
                "found": shared.found[index]}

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

    def _ask_to_stop(self, reason):
        self.reason = self.reason or reason
        self.shared.stop.set()
        self.shared.running.set()    # probudí i pozastavené pracovníky

    def _watch(self):
        """Hlídací vlákno: přijímá zprávy, měří čas a pozná havarovaného pracovníka."""
        try:
            remaining, last, last_log, stop_since = len(self.workers), time.monotonic(), 0.0, None
            while remaining:
                try:
                    kind, _, data = self.shared.results.get(timeout=0.05)
                except queue.Empty:
                    kind = None
                    if any(worker.exitcode for worker in self.workers):   # kód jiný než 0 = pád
                        raise RuntimeError("výpočetní proces nečekaně skončil")
                if kind == "rozpisy":
                    self.schedules += data
                elif kind == "hotovo":
                    remaining -= 1
                    for total, part in zip(self.tally, data):
                        total.update(part)
                elif kind == "chyba":
                    raise RuntimeError(data)
                now = time.monotonic()
                if self.state == RUNNING:    # doba pauzy se do času nepočítá
                    self.elapsed += now - last
                last = now
                if self.timeout and self.elapsed >= self.timeout:
                    self._ask_to_stop("vypršel časový limit")
                if self.shared.stop.is_set():
                    stop_since = stop_since or now
                    if now - stop_since > 10:
                        raise RuntimeError("pracovníci nereagují na pokyn k ukončení")
                if now - last_log > 5:
                    last_log = now
                    self.journal.med_write("prubeh", sync=True, state=self.state,
                                           found=self.shared.nocturnalCounter.value)
            self._finish()
        except Exception as error:
            if self.quitting:   # pracovníky ukončil med_quit, není to porucha
                return
            self._fail(error)
        self.journal.med_write("konec_vypoctu", sync=True, state=self.state, reason=self.reason,
                               found=self.shared.nocturnalCounter.value, error=self.error)
        self.journal.med_close()
        self.on_finish()

    def _finish(self):
        for worker in self.workers:
            worker.join()
        self.schedules.sort(key=self.problem.med_score, reverse=True)   # splněná přání napřed
        with self.guard:
            if sum(self.shared.tasks_done) == self.task_count:
                self.reason, self.state = "prohledány všechny možnosti", DONE
            elif self.reason:
                self.state = STOPPED
            else:
                self.reason, self.state = "nalezen požadovaný počet rozpisů", DONE

    def _fail(self, error):
        """Po havárii se ukončí všichni: mrtvý proces mohl držet zámek a ostatní by se zasekli."""
        for worker in self.workers:
            worker.terminate()
        with self.guard:
            self.error, self.reason, self.state = str(error), "chyba výpočtu", FAILED
