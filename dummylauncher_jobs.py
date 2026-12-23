"""
dummylauncher_jobs - Runs installs one at a time in the background and follows
their progress. Each is the command-line tool in a process of its own, which
stops when the app does; starting the same install again continues it.
"""

from __future__ import annotations

import itertools
import os
import re
import signal
import subprocess
import threading
from collections import deque
from typing import Callable, Dict, List, Optional

import dummylauncher_core as core

PROGRESS_RE = re.compile(r"Progress: ([\d.]+)")
ETA_RE = re.compile(r"ETA: ([\d:]+)")
WAITING, RUNNING, DONE, FAILED, CANCELLED = "waiting", "running", "done", "failed", "cancelled"


class Job:
    ids = itertools.count(1)

    def __init__(self, key: str, title: str, args: List[str], prepare: Optional[Callable[[], Dict[str, str]]]) -> None:
        self.id, self.key, self.title, self.args, self.prepare = next(self.ids), key, title, args, prepare
        self.state, self.percent, self.eta, self.message = WAITING, None, "", "Waiting"
        self.proc: Optional[subprocess.Popen] = None

    def public(self) -> Dict:
        return {k: getattr(self, k) for k in ("id", "key", "title", "state", "percent", "eta", "message")}


class Queue:
    def __init__(self) -> None:
        self.jobs: "deque[Job]" = deque(maxlen=50)
        self.lock = threading.Condition()
        self.closed = False
        self.thread: Optional[threading.Thread] = None

    def add(self, key: str, title: str, args: List[str], prepare: Optional[Callable[[], Dict[str, str]]] = None) -> Job:
        """prepare runs just before the job starts and returns extra environment variables for it."""
        with self.lock:
            job = next((j for j in self.jobs if j.key == key and j.state in (WAITING, RUNNING)), None)
            if job:
                return job
            job = Job(key, title, args, prepare)
            self.jobs.append(job)
            if not self.thread:
                self.thread = threading.Thread(target=self._work, daemon=True)
                self.thread.start()
            self.lock.notify_all()
            return job

    def list(self) -> List[Dict]:
        with self.lock:
            return [j.public() for j in self.jobs]

    def active(self) -> bool:
        return any(j["state"] in (WAITING, RUNNING) for j in self.list())

    def cancel(self, job_id: int) -> None:
        with self.lock:
            for job in self.jobs:
                if job.id == job_id and job.state in (WAITING, RUNNING):
                    job.state, job.message = CANCELLED, "Stopped. Install it again to continue."
                    self._stop(job)

    def clear(self) -> None:
        with self.lock:
            self.jobs = deque((j for j in self.jobs if j.state in (WAITING, RUNNING)), maxlen=50)

    def close(self) -> None:
        with self.lock:
            self.closed = True
            for job in self.jobs:
                self._stop(job)
            self.lock.notify_all()

    @staticmethod
    def _stop(job: Job) -> None:
        if job.proc and job.proc.poll() is None:
            try:
                os.killpg(job.proc.pid, signal.SIGTERM)  # the store's tool too
            except ProcessLookupError:
                pass

    def _work(self) -> None:
        while True:
            with self.lock:
                while not self.closed and not any(j.state == WAITING for j in self.jobs):
                    self.lock.wait()
                if self.closed:
                    return
                job = next(j for j in self.jobs if j.state == WAITING)
                job.state, job.message = RUNNING, "Starting"
            last = ""
            try:
                extra = job.prepare() if job.prepare else {}
                with self.lock:
                    if job.state != RUNNING or self.closed:
                        continue
                    job.proc = subprocess.Popen(
                        [*core.own_cli(), *job.args], env={**os.environ, **extra}, stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True,
                    )
                core.LOG_DIR.mkdir(parents=True, exist_ok=True)
                with job.proc.stdout, (core.LOG_DIR / f"install-{core.safe_slug(job.key)}.log").open("w", encoding="utf-8") as log:
                    for line in job.proc.stdout:
                        log.write(line)
                        last = self._read(job, line.strip()) or last
                code = job.proc.wait()
            except Exception as exc:  # shown to the user
                code, last = 1, str(exc) or type(exc).__name__
            with self.lock:
                if job.state == RUNNING:
                    job.state = DONE if code == 0 else FAILED
                    job.message = "Installed" if code == 0 else re.sub(r"^(warning|dummylauncher|\[?\w*\]? ?(ERROR|CRITICAL)): *", "", last) or f"Stopped with an error (code {code})."

    @staticmethod
    def _read(job: Job, line: str) -> str:
        found = PROGRESS_RE.search(line)
        if found:
            job.percent = min(float(found.group(1)), 100.0)
            eta = ETA_RE.search(line)
            job.eta, job.message = eta.group(1) if eta else "", "Downloading"
            return ""
        if job.state == RUNNING and line.endswith("...") and len(line) < 60:  # our own steps, such as "Unpacking..."
            job.message, job.percent, job.eta = line[:-3], None, ""
        elif job.state == RUNNING and line.startswith("Follow "):
            job.message, job.percent, job.eta = line, None, ""
        return line


queue = Queue()
