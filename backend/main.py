from __future__ import annotations

import os
import shutil
import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def _ensure_ffmpeg_on_path() -> None:
    """Đảm bảo ffmpeg/ffprobe thấy được khi PATH chưa cập nhật (vd. terminal Cursor)."""
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    extra = os.environ.get("FFMPEG_DIR", "").strip()
    if not extra and os.name == "nt":
        guess = Path(r"C:\ffmpeg\bin")
        if (guess / "ffmpeg.exe").is_file() and (guess / "ffprobe.exe").is_file():
            extra = str(guess)
    if not extra:
        return
    sep = os.pathsep
    cur = os.environ.get("PATH", "")
    parts = cur.split(sep) if cur else []
    if extra not in parts:
        os.environ["PATH"] = extra + sep + cur


_ensure_ffmpeg_on_path()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, HttpUrl

from .jobs import JobStore
from .pipeline import run_pipeline

ROOT = Path(__file__).resolve().parent.parent
WORK_ROOT = ROOT / "backend" / "work"
WORK_ROOT.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Auto Downloader — Lồng tiếng VI")
store = JobStore()
executor = ThreadPoolExecutor(max_workers=1)


class UrlPayload(BaseModel):
    url: str


def _run_job(job_id: str, url: str) -> None:
    run_pipeline(job_id, url, store)


@app.on_event("shutdown")
def _shutdown() -> None:
    executor.shutdown(wait=False)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"ok": "true"}


async def _run_job_async(job_id: str, url: str) -> None:
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(executor, _run_job, job_id, url)


@app.post("/api/jobs")
async def create_job(body: UrlPayload) -> dict:
    raw = body.url.strip()
    if not raw:
        raise HTTPException(400, "Thiếu URL")
    try:
        HttpUrl(raw)
    except Exception:
        raise HTTPException(400, "URL không hợp lệ")

    job_id = str(uuid.uuid4())
    work_dir = WORK_ROOT / job_id
    store.create(job_id, work_dir)

    asyncio.create_task(_run_job_async(job_id, raw))
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict:
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Không thấy job")
    return job.to_dict()


@app.get("/api/jobs/{job_id}/download")
def download_result(job_id: str):
    job = store.get(job_id)
    if not job or not job.result_video or not job.result_video.exists():
        raise HTTPException(404, "File chưa sẵn sàng")
    return FileResponse(
        path=str(job.result_video),
        filename="video_long_tieng_viet.mp4",
        media_type="video/mp4",
    )
