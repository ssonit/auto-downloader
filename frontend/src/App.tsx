import { useCallback, useEffect, useMemo, useState } from "react";
import "./App.css";

type JobStatus =
  | "queued"
  | "downloading"
  | "extracting"
  | "transcribing"
  | "translating"
  | "tts"
  | "merging"
  | "done"
  | "error";

type JobResponse = {
  id: string;
  status: JobStatus;
  step_detail: string;
  error: string | null;
  result_ready: boolean;
};

const STEP_ORDER: JobStatus[] = [
  "queued",
  "downloading",
  "extracting",
  "transcribing",
  "translating",
  "tts",
  "merging",
  "done",
];

const STEP_LABELS: Record<JobStatus, string> = {
  queued: "Xếp hàng — sẵn sàng xử lý",
  downloading: "Tải video chất lượng cao (yt-dlp)",
  extracting: "Tách audio — chuẩn bị cho Whisper",
  transcribing: "Speech-to-text (Whisper)",
  translating: "Dịch lời thoại sang Tiếng Việt",
  tts: "TTS tự nhiên (Edge) theo từng đoạn",
  merging: "ffmpeg — ghép timeline & mux video",
  done: "Hoàn tất",
  error: "Lỗi",
};

function stepIndex(status: JobStatus): number {
  if (status === "error") {
    return STEP_ORDER.indexOf("merging");
  }
  const i = STEP_ORDER.indexOf(status);
  return i === -1 ? 0 : i;
}

function effectiveStatus(status: JobStatus | undefined): JobStatus {
  if (!status || status === "queued") {
    return "downloading";
  }
  return status;
}

export default function App() {
  const [url, setUrl] = useState("");
  const [drag, setDrag] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<JobResponse | null>(null);
  const [busy, setBusy] = useState(false);

  const poll = useCallback(async (id: string) => {
    const r = await fetch(`/api/jobs/${id}`);
    if (!r.ok) return;
    const data = (await r.json()) as JobResponse;
    setJob(data);
    if (data.status === "done" || data.status === "error") {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    const tick = async () => {
      if (cancelled) return;
      await poll(jobId);
    };
    tick();
    const t = window.setInterval(tick, 1200);
    return () => {
      cancelled = true;
      window.clearInterval(t);
    };
  }, [jobId, poll]);

  const start = async () => {
    const u = url.trim();
    if (!u || busy) return;
    setBusy(true);
    setJob(null);
    const r = await fetch("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: u }),
    });
    if (!r.ok) {
      setBusy(false);
      setJob({
        id: "",
        status: "error",
        step_detail: "",
        error: "Không tạo được job — kiểm tra URL hoặc backend.",
        result_ready: false,
      });
      return;
    }
    const { job_id } = (await r.json()) as { job_id: string };
    setJobId(job_id);
  };

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDrag(false);
    const t = e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain");
    if (t) setUrl(t.trim());
  };

  const currentIdx = useMemo(() => {
    if (!job) return -1;
    return stepIndex(effectiveStatus(job.status));
  }, [job]);

  const downloadHref = job?.id ? `/api/jobs/${job.id}/download` : "#";

  return (
    <div className="shell">
      <div className="badge">Vibe stack · Kiến trúc sư + AI thợ xây</div>
      <h1>Thả link — nhận video lồng tiếng Việt theo timeline</h1>
      <p className="lead">
        Luồng: yt-dlp → ffmpeg tách âm thanh → Whisper → dịch VI → Edge TTS → ghép lại
        khớp từng đoạn trên timeline, mux bằng ffmpeg.
      </p>

      <div className="card">
        <div
          className={`dropzone ${drag ? "active" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={onDrop}
        >
          Kéo thả link video vào đây, hoặc dán URL bên dưới
        </div>
        <div className="row">
          <input
            className="input-url"
            placeholder="https://www.youtube.com/watch?v=…"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && start()}
          />
          <button className="btn btn-primary" type="button" disabled={busy} onClick={start}>
            {busy ? "Đang chạy…" : "Bắt đầu"}
          </button>
          {job?.result_ready ? (
            <a className="btn btn-ghost" href={downloadHref}>
              Tải MP4
            </a>
          ) : null}
        </div>

        <div className="steps">
          {STEP_ORDER.filter((s) => s !== "queued").map((s, i) => {
            const idx = stepIndex(s);
            let cls = "step pending";
            if (job) {
              if (idx < currentIdx) cls = "step done";
              else if (idx === currentIdx) {
                cls = job.status === "error" ? "step active err" : "step active";
              }
            }
            return (
              <div key={s} className={cls}>
                <span className="idx">{i + 1}</span>
                <div>
                  <div>{STEP_LABELS[s]}</div>
                  {job && idx === currentIdx && job.step_detail ? (
                    <div className="mono" style={{ marginTop: "0.35rem" }}>
                      {job.step_detail}
                    </div>
                  ) : null}
                </div>
              </div>
            );
          })}
        </div>

        {job?.status === "error" && job.error ? (
          <div className="status-bar error">
            <strong>Lỗi: </strong>
            {job.error}
          </div>
        ) : null}

        {job?.status === "done" ? (
          <div className="status-bar">
            Xong. Bấm <strong>Tải MP4</strong> để lưu file đã lồng tiếng.
          </div>
        ) : null}
      </div>

      <div className="flow-grid">
        <div className="flow-item">
          <strong>Kéo video</strong>
          yt-dlp lấy nguồn gọn; backend Python gọi trực tiếp thư viện, không boilerplate shell dài dòng.
        </div>
        <div className="flow-item">
          <strong>Âm thanh & dịch</strong>
          ffmpeg xuất WAV mono 16k → faster-whisper → GoogleTranslator (deep-translator) sang tiếng Việt.
        </div>
        <div className="flow-item">
          <strong>Lồng tiếng</strong>
          Edge TTS (vi-VN-HoaiMyNeural) từng đoạn, chỉnh tốc độ theo độ dài segment, overlay pydub đúng mốc thời gian.
        </div>
      </div>

      <p className="mono" style={{ marginTop: "2rem", textAlign: "center" }}>
        Backend: uvicorn … —port 8765 — Frontend: npm run dev (proxy /api → :8765)
      </p>
    </div>
  );
}
