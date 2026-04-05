# Auto Downloader — Lồng tiếng Việt từ URL video

Ứng dụng web giúp bạn **dán một link video** (ví dụ YouTube), hệ thống sẽ **tải video**, **nhận dạng lời thoại**, **dịch sang tiếng Việt**, **tạo giọng đọc (TTS)** và **ghép âm thanh lại khớp timeline** rồi trả về file MP4 có thể tải về.

---

## Giới thiệu hệ thống

### Mục tiêu

- Giảm thao tác thủ công: không cần tự tải từng bước rồi mở nhiều công cụ.
- Luồng xử lý **một cửa**: từ URL → video đã lồng tiếng Việt.
- Tách rõ **giao diện (frontend)** và **xử lý nặng (backend)** để dễ bảo trì và mở rộng.

### Luồng xử lý (pipeline)

1. **Tải nguồn** — [yt-dlp](https://github.com/yt-dlp/yt-dlp) tải video (định dạng ưu tiên MP4 khi có thể).
2. **Tách audio** — `ffmpeg` xuất WAV mono 16 kHz phục vụ nhận dạng.
3. **Speech-to-text** — [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (mặc định model `small`) tạo các đoạn có **thời điểm bắt đầu / kết thúc**.
4. **Dịch** — [deep-translator](https://github.com/nidhaloff/deep-translator) (Google) sang tiếng Việt theo từng đoạn.
5. **TTS** — [edge-tts](https://github.com/rany2/edge-tts) giọng `vi-VN-HoaiMyNeural`; mỗi đoạn được **chỉnh tốc độ** (`atempo`) cho gần đúng độ dài segment gốc.
6. **Ghép timeline** — [pydub](https://github.com/jiaaro/pydub) overlay từng đoạn âm thanh đúng mốc `start` của Whisper.
7. **Mux video** — `ffmpeg` ghép video gốc + track âm thanh mới (AAC), xuất `output_dubbed.mp4`.

File tạm và kết quả theo từng job nằm trong `backend/work/<job_id>/`.

### Kiến trúc tổng quan

| Thành phần | Công nghệ | Vai trò |
|------------|-----------|---------|
| Frontend | React 18, Vite 5, TypeScript | Form URL, theo dõi trạng thái từng bước, tải MP4 |
| Backend | FastAPI, Uvicorn | REST API, hàng đợi job (một job CPU tại một thời điểm) |
| Media / ML | ffmpeg, faster-whisper, yt-dlp, edge-tts, pydub | Toàn bộ pipeline trên |

---

## Yêu cầu hệ thống

- **Python** 3.10 trở lên (khuyến nghị 3.11+; với **3.13** cần gói `audioop-lts` — đã khai báo trong `requirements.txt`).
- **Node.js** 18+ (để chạy Vite).
- **ffmpeg** và **ffprobe** có trong `PATH`, hoặc cài tại `C:\ffmpeg\bin` trên Windows (backend có bootstrap), hoặc đặt biến **`FFMPEG_DIR`** trỏ tới thư mục chứa `ffmpeg` / `ffprobe`.
- **Mạng** ổn định: tải video, dịch, TTS và lần đầu tải model Whisper đều cần internet.

---

## Cài đặt

### 1. Clone / mở project

```bash
cd d:\Project\auto-downloader
```

### 2. ffmpeg

- Windows: tải bản build đầy đủ (có cả `ffmpeg.exe` và `ffprobe.exe`), thêm thư mục `bin` vào **PATH**, hoặc đặt ví dụ `C:\ffmpeg\bin` và đảm bảo hai file tồn tại (backend sẽ tự thêm vào `PATH` của process nếu chưa thấy trong PATH hệ thống).
- Kiểm tra:

```bash
ffmpeg -version
ffprobe -version
```

### 3. Backend (Python)

Tạo virtualenv (khuyến nghị):

```bash
python -m venv .venv
.venv\Scripts\activate
```

Cài dependency:

```bash
pip install -r backend\requirements.txt
```

**Python 3.13:** `audioop-lts` trong `requirements.txt` là bắt buộc để **pydub** hoạt động.

### 4. Frontend (Node)

```bash
cd frontend
npm install
```

---

## Chạy ứng dụng (môi trường phát triển)

Chạy **hai terminal** từ thư mục gốc project.

**Terminal 1 — API:**

```bash
cd d:\Project\auto-downloader
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8765
```

- Mặc định trong repo, **Vite proxy** `/api` trỏ tới cổng **8765** (một số máy Windows chặn cổng 8000; nếu bạn đổi cổng backend, hãy sửa `target` trong `frontend/vite.config.ts` cho khớp).
- Kiểm tra: mở [http://127.0.0.1:8765/api/health](http://127.0.0.1:8765/api/health).

**Terminal 2 — Giao diện:**

```bash
cd d:\Project\auto-downloader\frontend
npm run dev
```

Mở trình duyệt: [http://localhost:5173](http://localhost:5173) (hoặc cổng Vite in ra nếu 5173 đã bận).

---

## Biến môi trường (tùy chọn)

| Biến | Ý nghĩa | Mặc định |
|------|---------|----------|
| `WHISPER_MODEL` | Kích thước model faster-whisper (`tiny`, `base`, `small`, `medium`, …) | `small` |
| `TTS_VOICE` | Giọng Edge TTS | `vi-VN-HoaiMyNeural` |
| `FFMPEG_DIR` | Thư mục chứa `ffmpeg` / `ffprobe` nếu chưa có trong PATH | *(trống)*; trên Windows thử `C:\ffmpeg\bin` |

Ví dụ PowerShell trước khi chạy uvicorn:

```powershell
$env:WHISPER_MODEL = "base"
$env:TTS_VOICE = "vi-VN-NamMinhNeural"
```

---

## API (REST)

| Phương thức | Đường dẫn | Mô tả |
|-------------|-----------|--------|
| `GET` | `/api/health` | Kiểm tra API sống |
| `POST` | `/api/jobs` | Body JSON `{"url": "<https://...>"}` — tạo job, trả `job_id` |
| `GET` | `/api/jobs/{job_id}` | Trạng thái: `status`, `step_detail`, `result_ready`, `error` |
| `GET` | `/api/jobs/{job_id}/download` | Tải file MP4 khi xử lý xong |

CORS được cấu hình để phục vụ dev (kể cả gọi trực tiếp từ trình duyệt tới backend nếu cần).

---

## Cấu trúc thư mục

```
auto-downloader/
├── backend/
│   ├── main.py          # FastAPI, bootstrap PATH ffmpeg, định nghĩa route
│   ├── pipeline.py    # Luồng yt-dlp → whisper → dịch → TTS → pydub → ffmpeg
│   ├── jobs.py        # Trạng thái job trong bộ nhớ
│   ├── requirements.txt
│   └── work/            # Thư mục làm việc (gitignore), mỗi job một thư mục con
├── frontend/
│   ├── src/             # React (App, style)
│   ├── vite.config.ts   # Proxy /api → backend
│   └── package.json
├── README.md
└── .gitignore
```

---

## Build frontend (tĩnh)

```bash
cd frontend
npm run build
```

Thư mục `frontend/dist` chứa file tĩnh; có thể phục vụ bằng bất kỳ web server tĩnh nào và cấu hình reverse proxy `/api` tới Uvicorn (cần chỉnh URL API trong frontend nếu không dùng cùng origin).

---

## Xử lý sự cố thường gặp

| Hiện tượng | Gợi ý |
|------------|--------|
| `ModuleNotFoundError: No module named 'pyaudioop'` / lỗi **audioop** trên Python 3.13 | Chạy lại `pip install -r backend\requirements.txt` (có `audioop-lts`). |
| Backend không tìm thấy **ffmpeg** | Kiểm tra PATH; hoặc đặt `FFMPEG_DIR`; Windows: đặt bản build tại `C:\ffmpeg\bin`. |
| `WinError 10013` khi bind cổng 8000 | Đổi cổng uvicorn (ví dụ **8765**) và cập nhật `frontend/vite.config.ts`. |
| Dịch / TTS lỗi hoặc chậm | Kiểm tra mạng; dịch qua Google có thể bị giới hạn tần suất. |
| Video không tải được | Một số nguồn chặn yt-dlp; thử URL khác hoặc cập nhật `yt-dlp`: `pip install -U yt-dlp`. |
| Lần đầu chạy rất lâu | Whisper tải model về máy; lần sau cùng model sẽ nhanh hơn. |

---

## Giấy phép & trách nhiệm

- Chỉ tải và xử lý nội dung mà bạn **có quyền** sử dụng; tuân thủ điều khoản nền tảng và luật bản quyền địa phương.
- Repo tích hợp nhiều dịch vụ / thư viện bên thứ ba; xem giấy phép từng gói tương ứng.

---

*Tài liệu này mô tả hệ thống tại thời điểm phát triển; khi đổi cổng, proxy hoặc pipeline, nên cập nhật lại README cho đồng bộ.*
