import os, re, json, uuid, shutil, subprocess, threading
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_from_directory
from werkzeug.utils import secure_filename

APP_DIR = Path(__file__).resolve().parent
WORK_DIR = APP_DIR / "work"
OUTPUT_DIR = APP_DIR / "outputs"
WORK_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024
JOBS = {}

def run(cmd, timeout=None):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(p.stdout[-3500:] or "Command failed")
    return p.stdout

def require_tools():
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise RuntimeError(f"Nedostaje {tool}. Instaliraj FFmpeg i dodaj ga u PATH.")

def probe_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=noprint_wrappers=1:nokey=1", str(path)])
    return float(out.strip())

def download_video(url, folder):
    # yt-dlp supports public videos accessible to the user; do not bypass access controls.
    template = str(folder / "source.%(ext)s")
    run(["yt-dlp", "--no-playlist", "--max-filesize", "8G",
         "-f", "bv*+ba/b", "--merge-output-format", "mp4",
         "-o", template, url], timeout=60*60*4)
    candidates = list(folder.glob("source.*"))
    candidates = [p for p in candidates if p.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov")]
    if not candidates:
        raise RuntimeError("Preuzimanje nije uspelo ili YouTube nije dao dostupan video.")
    return candidates[0]

def transcribe(path):
    """Optional local transcription via faster-whisper. Returns word-timed segments."""
    try:
        from faster_whisper import WhisperModel
        model_name = os.getenv("WHISPER_MODEL", "base")
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        segments, info = model.transcribe(str(path), word_timestamps=True, vad_filter=True)
        out = []
        for seg in segments:
            words = []
            if seg.words:
                for w in seg.words:
                    words.append({"start": float(w.start), "end": float(w.end), "word": w.word.strip()})
            out.append({"start": float(seg.start), "end": float(seg.end),
                        "text": seg.text.strip(), "words": words})
        return out, info.language or "unknown"
    except ImportError:
        return [], "unavailable"
    except Exception:
        return [], "unavailable"

def audio_peaks(path, duration, folder):
    """Sample audio loudness once per second; spikes can indicate reactions or emphatic moments."""
    wav = folder / "audio.wav"
    run(["ffmpeg", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000",
         "-f", "wav", str(wav)], timeout=60*30)
    import wave, array, math
    values = []
    with wave.open(str(wav), "rb") as wf:
        rate, width, frames = wf.getframerate(), wf.getsampwidth(), wf.getnframes()
        raw = wf.readframes(frames)
    if width == 2:
        samples = array.array("h")
        samples.frombytes(raw)
        step = rate
        for i in range(0, len(samples), step):
            chunk = samples[i:i+step]
            if not chunk: continue
            rms = math.sqrt(sum(x*x for x in chunk)/len(chunk))
            values.append(rms)
    else:
        # fallback: no useful loudness score, but keep timeline populated
        values = [0.0] * max(1, int(duration))
    try: wav.unlink()
    except: pass
    return values

def choose_moments(duration, peaks, transcript):
    # Score one-second windows using loudness outliers + speech emphasis terms.
    if not peaks:
        peaks = [0.0] * max(1, int(duration))
    sorted_p = sorted(peaks)
    median = sorted_p[len(sorted_p)//2] if sorted_p else 0
    q90 = sorted_p[int((len(sorted_p)-1)*0.90)] if sorted_p else 0
    threshold = max(median * 1.65, q90 * 0.72, 100)
    scores = [min(1.0, p / max(threshold, 1)) for p in peaks]
    exciting = re.compile(r"\b(what|wow|no way|omg|insane|crazy|lets go|let's go|amazing|bruh|haha|lol|wtf|ne verujem|neverovatno|čekaj|cekaj|au|brate|kakav|ludilo|ha ha)\b", re.I)
    for seg in transcript:
        if exciting.search(seg["text"]):
            center = int((seg["start"] + seg["end"]) / 2)
            for i in range(max(0, center-8), min(len(scores), center+9)):
                scores[i] = min(1.0, scores[i] + 0.35)
    # Find local peaks, spaced apart. 18-50 sec clips, centered around the detected event.
    candidates = []
    for i, score in enumerate(scores):
        left = scores[i-2] if i >= 2 else -1
        right = scores[i+2] if i+2 < len(scores) else -1
        if score >= 0.45 and score >= left and score >= right:
            start = max(0, i - 14)
            end = min(int(duration), i + 22)
            if end - start >= 12:
                candidates.append((score, start, end, i))
    candidates.sort(reverse=True)
    selected = []
    for score, start, end, center in candidates:
        if all(abs(center - c["center"]) > 28 for c in selected):
            selected.append({"score": score, "start": start, "end": end, "center": center})
        if len(selected) >= 20: break
    if not selected:
        # fallback: evenly sample a few moments from the video
        n = min(5, max(1, int(duration // 90)))
        for k in range(n):
            center = int((k + 1) * duration / (n + 1))
            selected.append({"score": 0.3, "start": max(0, center-14),
                             "end": min(int(duration), center+22), "center": center})
    selected.sort(key=lambda x: x["start"])
    return selected

def subtitle_for_clip(transcript, start, end):
    rows = []
    for seg in transcript:
        s, e = max(0, seg["start"] - start), min(end-start, seg["end"] - start)
        if e > s and seg["text"].strip():
            rows.append((s, e, seg["text"].strip()))
    return rows

def ass_time(seconds):
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

def make_ass(rows, outpath):
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,64,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,2,70,70,190,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for s, e, txt in rows:
        txt = txt.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", " ")
        lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Default,,0,0,0,,{txt}\n")
    outpath.write_text("".join(lines), encoding="utf-8")

def create_clip(video, moment, transcript, outpath, work):
    start, end = moment["start"], moment["end"]
    ass = work / (outpath.stem + ".ass")
    make_ass(subtitle_for_clip(transcript, start, end), ass)
    # 9:16 crop, with burned-in captions. Keep a safe fallback if subtitles are absent.
    vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
    if ass.exists():
        escaped = str(ass).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        vf += f",subtitles='{escaped}'"
    run(["ffmpeg", "-y", "-ss", str(start), "-i", str(video), "-t", str(end-start),
         "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
         "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(outpath)],
        timeout=60*20)

def process_job(job_id, url):
    job = JOBS[job_id]
    folder = WORK_DIR / job_id
    folder.mkdir(parents=True, exist_ok=True)
    try:
        job.update(status="running", progress=5, message="Proveravam alate i pripremam obradu…")
        require_tools()
        job.update(progress=10, message="Preuzimam dostupan video…")
        video = download_video(url, folder)
        duration = probe_duration(video)
        if duration < 15:
            raise RuntimeError("Video je prekratak za izdvajanje klipova.")
        job.update(progress=25, message="AI pravi transkript (lokalno, ako je faster-whisper instaliran)…")
        transcript, language = transcribe(video)
        job.update(progress=45, message="Analiziram zvuk i tražim zanimljive trenutke…")
        peaks = audio_peaks(video, duration, folder)
        moments = choose_moments(duration, peaks, transcript)
        results = []
        for idx, moment in enumerate(moments, 1):
            job.update(progress=45 + int(50 * idx / len(moments)),
                        message=f"Pravim klip {idx}/{len(moments)}…")
            filename = f"{job_id}_clip_{idx:02d}.mp4"
            outpath = OUTPUT_DIR / filename
            create_clip(video, moment, transcript, outpath, folder)
            results.append({"filename": filename, "start": moment["start"], "end": moment["end"],
                            "score": round(moment["score"] * 100), "language": language})
        job.update(status="done", progress=100, message="Gotovo!", clips=results,
                   note=("Titlovi su automatski generisani." if transcript else
                         "FFmpeg je napravio klipove, ali titlovi nisu dostupni. Instaliraj faster-whisper za lokalne AI titlove."))
    except Exception as exc:
        job.update(status="error", message=str(exc)[:1200])
    finally:
        # Keep generated clips; remove large source files to save disk space.
        try: shutil.rmtree(folder, ignore_errors=True)
        except: pass

@app.route("/")
def index():
    return render_template("index.html")

@app.post("/api/jobs")
def create_job():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not re.match(r"^https?://(www\.)?(youtube\.com|youtu\.be)/", url, re.I):
        return jsonify(error="Unesi validan YouTube URL."), 400
    job_id = uuid.uuid4().hex[:10]
    JOBS[job_id] = {"id": job_id, "status": "queued", "progress": 0,
                    "message": "Zadatak je u redu čekanja.", "clips": []}
    threading.Thread(target=process_job, args=(job_id, url), daemon=True).start()
    return jsonify(id=job_id)

@app.get("/api/jobs/<job_id>")
def job_status(job_id):
    job = JOBS.get(job_id)
    if not job: return jsonify(error="Zadatak nije pronađen."), 404
    return jsonify(job)

@app.get("/outputs/<path:filename>")
def output_file(filename):
    return send_from_directory(OUTPUT_DIR, secure_filename(filename), as_attachment=True)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
