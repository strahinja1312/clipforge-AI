# ClipForge AI — YouTube-to-short-clips MVP

A local web app that accepts a completed YouTube video URL, downloads an accessible video using `yt-dlp`, analyzes audio loudness, optionally transcribes speech with local `faster-whisper`, selects candidate moments, and exports vertical 9:16 MP4 clips with burned-in subtitles when transcription is available.

## Requirements

- Python 3.10+
- FFmpeg and ffprobe installed and available on PATH
- A working internet connection for `yt-dlp`
- Recommended: 8 GB RAM or more for local Whisper transcription
- Use only videos you own or are authorized to download and edit. The app does not bypass logins, private-video restrictions, DRM, or other access controls. Follow YouTube's terms and applicable copyright law.

## Run locally

### Windows

1. Install Python from https://www.python.org/downloads/ and enable **Add Python to PATH**.
2. Install FFmpeg (including `ffmpeg` and `ffprobe`) and add its `bin` folder to PATH.
3. Extract this ZIP.
4. Open Command Prompt in the extracted `clipforge_ai` folder and run:

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

5. Open http://127.0.0.1:5000 in your browser.

### macOS

```bash
brew install ffmpeg
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000.

## Notes / limitations

- This is an MVP, not a production multi-user service. Jobs live in memory and stop if the server process stops.
- Selection is heuristic: audio loudness spikes and a small set of speech cues are used as signals. It cannot guarantee viral clips.
- `faster-whisper` runs locally and may download its model on first use. The default is `base`; set `WHISPER_MODEL=small` for better quality if your machine can handle it.
- If transcription/model loading fails, clips can still be generated but subtitles may be absent.
- Video crop is centered; face tracking, smart reframing, manual timeline editing, progress persistence, authentication, and cloud deployment are not included yet.
- Long videos require significant disk space and processing time. Generated outputs are in `outputs/`.
- Keep the service bound to localhost unless you add authentication, upload limits, job isolation, and secure deployment controls.
