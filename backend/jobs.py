from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class JobStatus(str, Enum):
    queued = "queued"
    downloading = "downloading"
    extracting = "extracting"
    transcribing = "transcribing"
    translating = "translating"
    tts = "tts"
    merging = "merging"
    done = "done"
    error = "error"


@dataclass
class Job:
    id: str
    work_dir: Path
    status: JobStatus = JobStatus.queued
    step_detail: str = ""
    error: str | None = None
    result_video: Path | None = None
    logs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status.value,
            "step_detail": self.step_detail,
            "error": self.error,
            "result_ready": self.result_video is not None
            and self.result_video.exists(),
        }


class JobStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}

    def create(self, job_id: str, work_dir: Path) -> Job:
        job = Job(id=job_id, work_dir=work_dir)
        with self._lock:
            self._jobs[job_id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def update(
        self,
        job_id: str,
        status: JobStatus | None = None,
        step_detail: str | None = None,
        error: str | None = None,
        result_video: Path | None = None,
        log: str | None = None,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            if status is not None:
                job.status = status
            if step_detail is not None:
                job.step_detail = step_detail
            if error is not None:
                job.error = error
            if result_video is not None:
                job.result_video = result_video
            if log:
                job.logs.append(log)
