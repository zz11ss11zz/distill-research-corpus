"""Bounded, process-isolated extraction. Only the parent publishes aggregate files."""
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from multiprocessing import get_context
import os


def worker_count(value):
    count = int(value)
    if count < 1 or (os.name == "nt" and count > 61):
        raise ValueError("Invalid process count")
    return count


def process_jobs(function, jobs, workers, *, ordered=False, initializer=None, initargs=()):
    """Yield (index, result) with bounded input and no shared PDFium state."""
    if workers == 1:
        for index, job in enumerate(jobs):
            yield index, function(*job)
        return

    jobs = enumerate(jobs)
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn"),
                             initializer=initializer, initargs=initargs) as pool:
        pending = {}
        while True:
            while len(pending) < workers:
                item = next(jobs, None)
                if item is None:
                    break
                index, job = item
                pending[pool.submit(function, *job)] = index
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
