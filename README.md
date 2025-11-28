# YouTube → DigitalOcean Spaces Archiver

This is a Streamlit app that downloads videos from a YouTube channel using `yt-dlp` and uploads them to DigitalOcean Spaces using `boto3`.

## Prerequisites

- Python 3.8+ (use `python3` on macOS)
- ffmpeg installed on the system (required by yt-dlp postprocessors)
  - macOS: `brew install ffmpeg`
- A DigitalOcean Spaces access key and secret (or S3-compatible credentials)

## Recommended setup (macOS / zsh)

1. Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

2. Install Python dependencies:

```bash
pip install -r requirements.txt
```

3. (Optional) Create a `.env` file or export env vars directly. See `.env.example` for variable names.

4. Run the Streamlit app:

```bash
streamlit run videoarchive.py
```

Streamlit will start a local web server and print a URL to open in your browser (usually http://localhost:8501).

## Environment variables

You can either paste credentials into the sidebar form in the app, or set these environment variables:

- DO_ACCESS_KEY
- DO_SECRET_KEY
- DO_REGION (default: `blr1`)
- DO_BUCKET (default: `dev.hiffi`)
- DO_ENDPOINT (default: `https://blr1.digitaloceanspaces.com`)

Example `.env` (do NOT commit to VCS):

```
DO_ACCESS_KEY=your_access_key
DO_SECRET_KEY=your_secret_key
DO_REGION=blr1
DO_BUCKET=dev.hiffi
DO_ENDPOINT=https://blr1.digitaloceanspaces.com
```

## Notes and security

- The defaults in the app are intentionally read from environment variables; do not hard-code secrets in source.
- `yt-dlp` requires `ffmpeg` to be installed for thumbnails/subtitle embedding.
- The app processes videos sequentially and cleans up temporary files after each video; for large channels consider adding rate limits or chunking.

If you'd like, I can also:

- Add a `.gitignore` and `.env.example` to help keep secrets out of git
- Add a small health-check/logging wrapper or unit tests
- Make the download/upload operations parallel (careful with rate limits)
# youtubeArchive
