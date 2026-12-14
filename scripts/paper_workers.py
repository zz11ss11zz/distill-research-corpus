"""Bounded, process-isolated extraction. Only the parent publishes aggregate files."""
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from math import isqrt
from multiprocessing import get_context
import os
from pathlib import Path


def worker_count(value):
    if value == "auto":
        return value
    count = int(value)
    if count < 1 or (os.name == "nt" and count > 61):
        raise ValueError("Invalid process count")
    return count


def available_memory():
    """Best-effort available physical bytes without adding a dependency."""
    try:
        if os.name == "nt":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                            ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                            ("other", ctypes.c_uint64 * 5)]

            status = MemoryStatus()
            status.length = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.available
        else:
            for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, AttributeError, IndexError):
        pass
    return None


def cpu_slots():
    count = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    if hasattr(os, "sched_getaffinity"):
        count = min(count, len(os.sched_getaffinity(0)))
    return max(1, count)


class PaperSchedule:
    """Bound one stage. Only the coordinator adjusts admission of new papers."""

    def __init__(self, requested, total, *, reading=False):
        self.mode = worker_count(requested)
        self.limit = total
        self.changes = []
        self.healthy = self.peak = 0
        if self.mode == "auto":
            # Leave half the available RAM to the host. Budget 512 MiB for
            # parsing or 1 GiB for a renderer plus its external reader.
            memory = available_memory()
            cpu = cpu_slots()
            memory_slots = max(1, memory // (1 << (31 if reading else 30))) if memory is not None else isqrt(cpu)
            self.limit = min(total, cpu, memory_slots, 61 if os.name == "nt" else cpu)
            budget = os.environ.get("DISTILL_WORKER_LIMIT")
            if budget is not None:
                self.limit = min(self.limit, worker_count(int(budget)))
        else:
            self.limit = min(total, self.mode)
        self.initial = self.limit
        if reading and self.mode == "auto" and self.limit:
            self.initial = isqrt(self.limit - 1) + 1
        self.active = self.initial

    def observe(self, report, completed, total):
        if self.mode != "auto" or report["status"] == "cached" or completed >= total:
            return
        previous = self.active
        if report.get("transport_errors"):
            self.active = max(1, self.active // 2)
            self.healthy = 0
            reason = "reader_pressure"
        elif report["status"] == "read":
            self.healthy += 1
            if self.healthy < self.active or total - completed <= self.active:
                return
            self.active = min(self.limit, self.active + 1)
            self.healthy = 0
            reason = "successful_reads"
        else:
            self.healthy = 0
            return
        if previous != self.active:
            self.changes.append(dict(completed=completed, slots=self.active, reason=reason))
            print(f"PDF reader slots {previous} -> {self.active} ({reason})", flush=True)

    def summary(self):
        return dict(requested=self.mode, limit=self.limit, initial=self.initial,
                    peak_in_flight=self.peak, changes=self.changes)


def process_jobs(function, jobs, schedule, *, ordered=False, initializer=None, initargs=()):
    """Yield (index, result) with bounded input and no shared PDFium state."""
    if not schedule.limit:
        return
    print(f"PDF {function.__name__} workers={schedule.mode} initial={schedule.initial} "
          f"limit={schedule.limit}", flush=True)
    if schedule.limit == 1:
        for index, job in enumerate(jobs):
            schedule.peak = 1
            yield index, function(*job)
        return

    jobs = enumerate(jobs)
    with ProcessPoolExecutor(max_workers=schedule.limit, mp_context=get_context("spawn"),
                             initializer=initializer, initargs=initargs) as pool:
        pending = {}
        while True:
            while len(pending) < schedule.active:
                item = next(jobs, None)
                if item is None:
                    break
                index, job = item
                pending[pool.submit(function, *job)] = index
                schedule.peak = max(schedule.peak, len(pending))
            if not pending:
                break
            # Keep text extraction streaming in inventory order. Model calls can
            # finish out of order so a long paper does not stall the other slots.
            if ordered:
                ready = [next(iter(pending))]
            else:
                ready, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in ready:
                yield pending.pop(future), future.result()
