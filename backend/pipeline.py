from __future__ import annotations

import asyncio
import os
import subprocess
from pathlib import Path

import edge_tts
import yt_dlp
from deep_translator import GoogleTranslator
from faster_whisper import WhisperModel
from pydub import AudioSegment

from .jobs import JobStatus, JobStore

WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small")
TTS_VOICE = os.environ.get("TTS_VOICE", "vi-VN-HoaiMyNeural")


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def _ffprobe_duration(path: Path) -> float:
    r = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(r.stdout.strip())


def _atempo_chain(factor: float) -> str:
    """factor = current_duration / target_duration (>1 = speed up)."""
    filters: list[str] = []
    f = factor
    while f > 2.0 + 1e-6:
        filters.append("atempo=2.0")
        f /= 2.0
    while f < 0.5 - 1e-6:
        filters.append("atempo=0.5")
        f /= 0.5
    filters.append(f"atempo={max(0.5, min(2.0, f)):.6f}")
    return ",".join(filters)


def _stretch_audio_to_duration(src: Path, dst: Path, target_sec: float) -> None:
    if target_sec <= 0.05:
        AudioSegment.silent(duration=int(target_sec * 1000)).export(
            str(dst), format="wav"
        )
        return
    cur = _ffprobe_duration(src)
    if cur <= 0:
        AudioSegment.silent(duration=int(target_sec * 1000)).export(
            str(dst), format="wav"
        )
        return
    factor = cur / target_sec
    af = _atempo_chain(factor)
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src),
            "-af",
            af,
            str(dst.with_suffix(".tmp.wav")),
        ]
    )
    seg = AudioSegment.from_file(str(dst.with_suffix(".tmp.wav")))
    target_ms = int(target_sec * 1000)
    if len(seg) > target_ms:
        seg = seg[:target_ms]
    elif len(seg) < target_ms:
        seg = seg + AudioSegment.silent(duration=target_ms - len(seg))
    seg.export(str(dst), format="wav")
    dst.with_suffix(".tmp.wav").unlink(missing_ok=True)


async def _edge_tts_save(text: str, out_mp3: Path) -> None:
    comm = edge_tts.Communicate(text.strip() or " ", TTS_VOICE)
    await comm.save(str(out_mp3))


def download_video(url: str, out_dir: Path, _log: list[str]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(out_dir / "source.%(ext)s")
    ydl_opts: dict = {
        "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "merge_output_format": "mp4",
        "outtmpl": out_tmpl,
        "quiet": True,
        "no_warnings": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])
    candidates = sorted(
        out_dir.glob("source.*"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for f in candidates:
        if f.suffix.lower() in {".mp4", ".webm", ".mkv"}:
            return f
    raise RuntimeError("Không tìm thấy file video sau khi tải.")


def extract_audio_wav(video: Path, wav: Path) -> None:
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video),
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "16000",
            "-ac",
            "1",
            str(wav),
        ]
    )


def run_pipeline(job_id: str, url: str, store: JobStore) -> None:
    job = store.get(job_id)
    if not job:
        return
    work = job.work_dir
    work.mkdir(parents=True, exist_ok=True)
    translator = GoogleTranslator(source="auto", target="vi")

    try:
        store.update(
            job_id,
            status=JobStatus.downloading,
            step_detail="Đang tải video (yt-dlp)…",
        )
        video_path = download_video(url, work, job.logs)

        store.update(
            job_id,
            status=JobStatus.extracting,
            step_detail="Đang tách track âm thanh (ffmpeg)…",
        )
        wav_path = work / "speech.wav"
        extract_audio_wav(video_path, wav_path)
        video_dur = _ffprobe_duration(video_path)

        store.update(
            job_id,
            status=JobStatus.transcribing,
            step_detail=f"Whisper ({WHISPER_MODEL}) đang nhận dạng…",
        )
        model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
        segments_gen, _ = model.transcribe(
            str(wav_path),
            beam_size=5,
            vad_filter=True,
        )
        segments: list[dict] = []
        for s in segments_gen:
            t = (s.text or "").strip()
            if not t:
                continue
            segments.append(
                {"start": float(s.start), "end": float(s.end), "text": t}
            )

        if not segments:
            raise RuntimeError("Không phát hiện lời thoại trong video.")

        store.update(
            job_id,
            status=JobStatus.translating,
            step_detail="Đang dịch sang Tiếng Việt…",
        )
        for seg in segments:
            try:
                seg["vi"] = translator.translate(seg["text"])
            except Exception:
                seg["vi"] = seg["text"]

        store.update(
            job_id,
            status=JobStatus.tts,
            step_detail="Edge TTS — tạo giọng đọc theo từng đoạn…",
        )
        tts_dir = work / "tts"
        tts_dir.mkdir(exist_ok=True)
        piece_wavs: list[Path] = []
        for i, seg in enumerate(segments):
            mp3 = tts_dir / f"seg_{i:04d}.mp3"
            wav_piece = tts_dir / f"seg_{i:04d}.wav"
            asyncio.run(_edge_tts_save(seg["vi"], mp3))
            span = max(0.05, seg["end"] - seg["start"])
            _stretch_audio_to_duration(mp3, wav_piece, span)
            piece_wavs.append(wav_piece)

        store.update(
            job_id,
            status=JobStatus.merging,
            step_detail="Ghép timeline + mux vào video…",
        )
        base_ms = int(video_dur * 1000) + 500
        mix = AudioSegment.silent(duration=base_ms)
        for seg, wav_piece in zip(segments, piece_wavs):
            chunk = AudioSegment.from_file(str(wav_piece))
            pos = int(seg["start"] * 1000)
            mix = mix.overlay(chunk, position=pos)

        dubbed_wav = work / "dub.wav"
        mix.export(str(dubbed_wav), format="wav")

        out_video = work / "output_dubbed.mp4"
        _run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(video_path),
                "-i",
                str(dubbed_wav),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                str(out_video),
            ]
        )

        store.update(
            job_id,
            status=JobStatus.done,
            step_detail="Hoàn tất.",
            result_video=out_video,
        )
    except Exception as e:
        store.update(
            job_id,
            status=JobStatus.error,
            step_detail="Lỗi",
            error=str(e),
        )
