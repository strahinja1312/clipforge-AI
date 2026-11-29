# ClipForge AI — web deployment bundle

This is a deploy-ready **prototype**, not a website that has already been published. The app needs to be connected to a hosting account and tested after deployment.

## Easiest route to a public URL

1. Create a GitHub repository and upload the contents of this folder.
2. Create a Render account and connect that repository.
3. Use the included `render.yaml` Blueprint configuration.
4. Deploy and wait for the service URL, usually `https://<service-name>.onrender.com`.

Render may require you to confirm the service settings in its dashboard. The service will be public once deployed; do not publish private credentials.

## Important limitations before public use

- Free web services may sleep and their local filesystem is ephemeral. Video files and in-memory job status can be lost on restarts.
- A single web process is used for this prototype; long jobs can compete with web requests.
- The free plan may not have enough memory, disk, or processing time for long streams and local speech-to-text.
- This is not production hardened: add authentication, request quotas, persistent object storage, durable job queue, cleanup, and per-user isolation before inviting others.
- Video downloading depends on availability and the platform's terms. Only process videos you own or are authorized to use. No access controls are bypassed.

## Local preview

Install Python and FFmpeg, then:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000.
