"""Bounded, process-isolated extraction. Only the parent publishes aggregate files."""
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from math import isqrt
from multiprocessing import get_context
import os
from pathlib import Path
from time import monotonic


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


def cpu_times():
    """Cumulative idle and total times, or None when no host probe is available."""
    try:
        if os.name == "nt":
            import ctypes
            idle, kernel, user = (ctypes.c_uint64() for _ in range(3))
            if ctypes.windll.kernel32.GetSystemTimes(
                    ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                return idle.value, kernel.value + user.value  # kernel includes idle on Windows
        else:
            with Path("/proc/stat").open(encoding="ascii") as stream:
                fields = [int(x) for x in stream.readline().split()[1:9]]
            return fields[3] + fields[4], sum(fields)
    except (OSError, AttributeError, ValueError, IndexError):
        pass
    return None


def paper_weight(doc):
    """Estimate concurrent memory pressure using information already in the inventory."""
    pages = doc.get("pages") or []
    size_units = 1 + (doc.get("size_bytes") or 0) // (32 << 20)
    page_units = 1 + len(pages) // 24
    # Scans and pages with little text rely more heavily on image rendering.
    sparse = sum(len((p.get("text") or "").strip()) < 80 for p in pages)
    return min(4, max(size_units, page_units, 1 + sparse // 8))


class PaperSchedule:
    """Bound one stage. Only the coordinator adjusts admission of new papers."""

    def __init__(self, requested, total, *, reading=False):
        self.mode = worker_count(requested)
        self.limit = total
        self.changes = []
        self.healthy = self.peak = 0
        self.reading = reading
        self.peak_weight = self.heavy_papers = 0
        self.last_probe = monotonic()
        self.last_cpu = cpu_times() if self.mode == "auto" else None
        self.memory_per_slot = 1 << (31 if reading else 30)
        if self.mode == "auto":
            # Leave half the available RAM to the host. Budget 512 MiB for
            # parsing or 1 GiB for a renderer plus its external reader.
            memory = available_memory()
            cpu = cpu_slots()
            memory_slots = max(1, memory // self.memory_per_slot) if memory is not None else isqrt(cpu)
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
        self.capacity = self.limit

    def refresh(self, completed):
        # Only change admission between jobs. Never interrupt a live reader.
        now = monotonic()
        if self.mode != "auto" or now - self.last_probe < 1:
            return
        self.last_probe = now
        available = available_memory()
        cpu = cpu_times()
        capacity = min(self.limit, cpu_slots())
        reason = "resource_recovery"
        if available is not None and available // self.memory_per_slot < capacity:
            capacity = max(1, available // self.memory_per_slot)
            reason = "memory_pressure"
        if cpu and self.last_cpu:
            idle = cpu[0] - self.last_cpu[0]
            elapsed = cpu[1] - self.last_cpu[1]
            if elapsed > 0 and 0 <= idle < 0.05 * elapsed and capacity >= self.active:
                capacity = max(1, self.active - 1)
                reason = "cpu_pressure"
        self.last_cpu = cpu
        self.capacity = capacity
        previous = self.active
        self.active = min(self.active if self.reading else self.limit, capacity)
        if self.active != previous:
            self.healthy = 0
            self.changes.append(dict(completed=completed, slots=self.active, reason=reason))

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
            self.active = min(self.capacity, self.active + 1)
            self.healthy = 0
            reason = "successful_reads"
        else:
            self.healthy = 0
            return
        if previous != self.active:
            self.changes.append(dict(completed=completed, slots=self.active, reason=reason))
            print(f"PDF reader slots {previous} -> {self.active} ({reason})", flush=True)

    def summary(self):
        return dict(requested=self.mode, limit=self.limit, initial=self.initial, current=self.active,
                    peak_in_flight=self.peak, peak_weight=self.peak_weight,
                    heavy_papers=self.heavy_papers, changes=self.changes)


def process_jobs(function, jobs, schedule, *, ordered=False, initializer=None, initargs=()):
    """Yield (index, result) with bounded input and no shared PDFium state."""
    if not schedule.limit:
        return
    print(f"PDF {function.__name__} workers={schedule.mode} initial={schedule.initial} "
          f"limit={schedule.limit}", flush=True)
    if schedule.limit == 1:
        for index, job in enumerate(jobs):
            schedule.peak = schedule.peak_weight = 1
            yield index, function(*job)
        return

    jobs = enumerate(jobs)
    completed = 0
    item = next(jobs, None)
    with ProcessPoolExecutor(max_workers=schedule.limit, mp_context=get_context("spawn"),
                             initializer=initializer, initargs=initargs) as pool:
        pending = {}
        used = 0
        while item is not None or pending:
            schedule.refresh(completed)
            while item is not None and len(pending) < schedule.active:
                index, job = item
                weight = 1
                if schedule.mode == "auto":
                    weight = paper_weight(job[0] if schedule.reading else job[1])
                # An oversized paper is admitted alone even at the minimum budget.
                if pending and used + weight > schedule.capacity:
                    break
                pending[pool.submit(function, *job)] = (index, weight)
                used += weight
                schedule.peak_weight = max(schedule.peak_weight, used)
                schedule.heavy_papers += int(weight > 1)
                schedule.peak = max(schedule.peak, len(pending))
                item = next(jobs, None)
            # Keep text extraction streaming in inventory order. Model calls can
            # finish out of order so a long paper does not stall the other slots.
            if ordered:
                ready = [next(iter(pending))]
            else:
                ready, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in ready:
                index, weight = pending.pop(future)
                used -= weight
                completed += 1
                yield index, future.result()
