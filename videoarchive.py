import streamlit as st
import yt_dlp
import boto3
from botocore.config import Config
import urllib.parse
import os
import glob
import shutil
import json
from datetime import datetime
from botocore.exceptions import NoCredentialsError
from dotenv import load_dotenv


# Exception used to abort an in-progress download when the user requests stop
class DownloadCancelled(Exception):
    pass

# Load local .env if present (don't commit .env to VCS).
# We try `.env` first, then fall back to `.env.example` if env vars are not set there.
load_dotenv(dotenv_path=".env", override=False)
# Load example only as a fallback (do not override real .env)
load_dotenv(dotenv_path=".env.example", override=False)

# --- CONFIGURATION & CONSTANTS ---
# Sensitive values should be provided via environment variables.
# Example env names: DO_ACCESS_KEY, DO_SECRET_KEY, DO_REGION, DO_BUCKET, DO_ENDPOINT
DEFAULT_ACCESS_KEY = os.environ.get('DO_ACCESS_KEY', '')
DEFAULT_SECRET_KEY = os.environ.get('DO_SECRET_KEY', '')
DEFAULT_REGION = os.environ.get('DO_REGION', 'blr1')
DEFAULT_BUCKET = os.environ.get('DO_BUCKET', 'dev.hiffi')
DEFAULT_ENDPOINT = os.environ.get('DO_ENDPOINT', 'https://blr1.digitaloceanspaces.com')

st.set_page_config(page_title="YouTube to DigitalOcean Archiver", layout="wide")

st.title("📺 YouTube Channel Archiver")
st.markdown("Download videos from a channel and upload them to DigitalOcean Spaces, organized by folders.")

# --- SIDEBAR: CREDENTIALS ---
with st.sidebar:
    st.header("DigitalOcean Configuration")
    
    # By default the fields are pre-filled from environment variables if present.
    do_access_key = st.text_input("Access Key ID", value=DEFAULT_ACCESS_KEY, type="password")
    do_secret_key = st.text_input("Secret Access Key", value=DEFAULT_SECRET_KEY, type="password")
    do_region = st.text_input("Region", value=DEFAULT_REGION)
    do_bucket = st.text_input("Bucket Name", value=DEFAULT_BUCKET)
    do_endpoint = st.text_input("Endpoint URL", value=DEFAULT_ENDPOINT)
    
    st.info("Credentials pre-filled based on your request.")
    
    st.markdown("---")
    st.header("YouTube Configuration")
    cookies_file = st.text_input("Cookies File Path (optional)", value=os.environ.get('YT_COOKIES_FILE', ''), help="Path to cookies.txt file to avoid bot detection. See yt-dlp docs for how to export cookies.")
    use_cookies_browser = st.checkbox("Use cookies from browser", value=False, help="Extract cookies from your default browser (Chrome/Firefox)")

# --- MAIN INTERFACE ---
channel_url = st.text_input("YouTube Channel URL", placeholder="https://www.youtube.com/@foetimez74716")

# Range selection (1-based). Leave end as 0 or blank to mean 'to end'.
col1, col2 = st.columns([1,1])
with col1:
    start_index = st.number_input("Start at (1-based)", min_value=1, value=1, step=1)
with col2:
    end_index = st.number_input("End at (1-based, 0 = all)", min_value=0, value=0, step=1)

# Always use DigitalOcean as destination
destination = "DigitalOcean"

# Cancellation flag for stopping long-running processing
if 'stop_processing' not in st.session_state:
    st.session_state['stop_processing'] = False

# Stop button (user can click to request a graceful stop between videos)
if st.button("Stop Processing"):
    st.session_state['stop_processing'] = True
    st.warning("Stop requested — the current operation will stop after the current video finishes or at the next check point.")

# Single video URL quick-run
st.markdown("---")
single_video_url = st.text_input("Single YouTube Video URL (optional)", placeholder="https://www.youtube.com/watch?v=... or youtu.be/...")

# --- HELPER FUNCTIONS ---

def get_s3_client(access_key, secret_key, region, endpoint):
    """Initialize Boto3 client for DigitalOcean Spaces"""
    session = boto3.session.Session()
    # Use signature v4 and path-style addressing which is more compatible
    # with DigitalOcean Spaces (especially when bucket names contain dots).
    cfg = Config(signature_version='s3v4', s3={'addressing_style': 'path'})
    return session.client('s3',
                          region_name=region,
                          endpoint_url=endpoint,
                          aws_access_key_id=access_key,
                          aws_secret_access_key=secret_key,
                          config=cfg)

def upload_file_to_space(client, bucket, local_path, s3_path):
    """Uploads a file to DO Spaces"""
    try:
        # Percent-encode the key to avoid problematic characters in the request URL
        safe_key = urllib.parse.quote(s3_path, safe='/')
        # boto3's upload_file expects the raw key; using the quoted key works around
        # issues that sometimes occur when keys contain spaces or special characters.
        client.upload_file(local_path, bucket, safe_key)
        return True
    except FileNotFoundError:
        st.error(f"The file was not found: {local_path}")
        return False
    except NoCredentialsError:
        st.error("Credentials not available")
        return False
    except Exception as e:
        # Show more detail to help debugging (error type and message)
        st.error(f"Upload failed ({type(e).__name__}): {str(e)}")
        return False

def clean_filename(title):
    """Matches yt-dlp's restrict-filenames logic roughly for folder names"""
    keep_characters = (' ', '.', '_')
    return "".join(c for c in title if c.isalnum() or c in keep_characters).rstrip()

# --- MAIN LOGIC ---

if st.button("Start Archiving"):
    if not channel_url:
        st.error("Please enter a YouTube Channel URL.")
    elif not cookies_file and not use_cookies_browser:
        st.warning("⚠️ **No cookies configured!** YouTube will likely block downloads due to bot detection.")
        st.info("💡 **To fix this:**\n1. Export cookies from your browser (see COOKIES_GUIDE.md)\n2. Upload cookies.txt to the server\n3. Enter the path in the sidebar under 'YouTube Configuration'\n4. Or check 'Use cookies from browser' if Chrome is available on the server")
        st.stop()
    else:
        st.write("---")
        status_text = st.empty()
        progress_bar = st.progress(0)
        
        # Reset any previous stop request when starting
        st.session_state['stop_processing'] = False

        # 1. Initialize S3 Client
        try:
            s3 = get_s3_client(do_access_key, do_secret_key, do_region, do_endpoint)
            # Attempt a lightweight connectivity check. Some credential sets
            # are intentionally scoped to a single bucket and do not permit
            # ListBuckets; treat AccessDenied for listing as a non-fatal warning
            # and allow the workflow to continue (upload errors will be handled
            # per-file).
            try:
                s3.list_buckets()
                st.success("✅ Connected to DigitalOcean Spaces")
            except Exception as sub_e:
                msg = str(sub_e)
                if 'AccessDenied' in msg or '403' in msg:
                    st.warning("⚠️ Connected to DigitalOcean (credentials accepted) but listing buckets is denied by policy. Proceeding — uploads may still succeed if the key has access to the target bucket.")
                else:
                    st.error(f"❌ Could not connect to DigitalOcean: {sub_e}")
                    st.stop()
        except Exception as e:
            st.error(f"❌ Could not create S3 client: {e}")
            st.stop()

    # 2. Fetch Video List (Flat Playlist)
        status_text.text("Fetching channel metadata (this might take a moment)...")
        
        ydl_opts_meta = {
            'extract_flat': True,
            'quiet': True,
            'ignoreerrors': True,
        }
        
        # Add cookies to metadata extraction if provided
        if cookies_file and os.path.exists(cookies_file):
            ydl_opts_meta['cookiefile'] = cookies_file
        elif use_cookies_browser:
            ydl_opts_meta['cookiesfrombrowser'] = ('chrome',)

        video_list = []
        channel_name_slug = "unknown_channel"

        with yt_dlp.YoutubeDL(ydl_opts_meta) as ydl:
            try:
                info = ydl.extract_info(channel_url, download=False)
                
                # Try to get channel name
                if 'uploader' in info:
                    channel_name_slug = clean_filename(info['uploader'])
                elif 'title' in info:
                    channel_name_slug = clean_filename(info['title'])
                
                # Handle cases where URL is a playlist vs a channel
                if 'entries' in info:
                    video_list = list(info['entries'])
                else:
                    video_list = [info] # Single video case
                    
                st.info(f"Found {len(video_list)} videos in channel: **{channel_name_slug}**")
                
            except Exception as e:
                st.error(f"Error fetching channel info: {e}")
                st.stop()

        # 3. Process Videos Sequentially
        # Apply user-provided range (1-based indices)
        total_videos = len(video_list)
        # convert to 0-based slice
        s_idx = max(0, int(start_index) - 1)
        if end_index and int(end_index) > 0:
            e_idx = min(total_videos, int(end_index))
        else:
            e_idx = total_videos

        # Clamp
        s_idx = min(s_idx, total_videos - 1) if total_videos > 0 else 0
        if s_idx >= e_idx:
            st.error("Invalid range: start must be before end and within the number of videos.")
            st.stop()

        # Slice the video list to process
        video_list = video_list[s_idx:e_idx]
        total_videos = len(video_list)
        
        # specific temp folder for this session
        temp_base_dir = "temp_downloads"
        if os.path.exists(temp_base_dir):
            shutil.rmtree(temp_base_dir)
        os.makedirs(temp_base_dir, exist_ok=True)

        for i, entry in enumerate(video_list):
            if not entry: continue # Skip empty entries

            # Check for a user-requested stop before starting this video
            if st.session_state.get('stop_processing'):
                status_text.warning("⏹️ Processing stopped by user.")
                break
            
            video_id = entry.get('id')
            # Entry from extract_flat may not include full metadata; fetch details for title/description
            video_url = entry.get('url') or f"https://www.youtube.com/watch?v={video_id}"

            # Fetch full metadata for each video to ensure we have description/title
            try:
                meta_opts = {'quiet': True, 'ignoreerrors': True}
                # Add cookies to metadata extraction if provided
                if cookies_file and os.path.exists(cookies_file):
                    meta_opts['cookiefile'] = cookies_file
                elif use_cookies_browser:
                    meta_opts['cookiesfrombrowser'] = ('chrome',)
                
                with yt_dlp.YoutubeDL(meta_opts) as meta_dl:
                    full_info = meta_dl.extract_info(video_url, download=False)
                    # extract_info can return None, so ensure we have a dict
                    if full_info is None:
                        full_info = {}
            except Exception:
                full_info = {}

            # Ensure full_info is a dict before using .get()
            if not isinstance(full_info, dict):
                full_info = entry if isinstance(entry, dict) else {}

            video_title = full_info.get('title') or entry.get('title') or f"video_{video_id}"
            video_description = full_info.get('description', '')
            clean_title = clean_filename(video_title)
            
            current_progress = (i / total_videos)
            progress_bar.progress(current_progress)
            status_text.markdown(f"**Processing {i+1}/{total_videos}:** `{video_title}`")
            st.info("📥 Downloading video and thumbnail (subtitles are optional and won't block download if unavailable)")

            # A. Download Phase
            # Options matched to user request:
            # - Write thumbnail (jpg)
            # - Write subs (en, auto)
            # - Embed subs
            # - Restrict filenames
            
            # Ensure we produce an MP4, thumbnail jpg, and subtitles (srt) if available. Use merge_output_format to force mp4
            ydl_opts_download = {
                'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best',
                'merge_output_format': 'mp4',
                'outtmpl': f'{temp_base_dir}/{clean_title}/%(title)s.%(ext)s', # Save in a subfolder named after title
                'writethumbnail': True,
                # Request English subtitle files only and prefer srt for readability (optional - won't fail if not available)
                'writesubtitles': True,
                'writeautomaticsub': True,
                'subtitleslangs': ['en'],
                'subtitlesformat': 'srt',
                'skip_download': False,  # Ensure video is always downloaded
                'restrictfilenames': True,
                # Show errors so we can debug, but ignore subtitle errors
                'quiet': False,
                'no_warnings': False,
                'ignoreerrors': True,  # Set to True so subtitle failures don't block video download
            }
            
            # Add cookie support to avoid bot detection
            if cookies_file and os.path.exists(cookies_file):
                ydl_opts_download['cookiefile'] = cookies_file
                st.info(f"🍪 Using cookies from: {cookies_file}")
            elif use_cookies_browser:
                # Try to extract cookies from browser
                ydl_opts_download['cookiesfrombrowser'] = ('chrome',)  # Default to chrome
                st.info("🍪 Using cookies from browser")
            
            # Add postprocessors only if FFmpeg is available
            if shutil.which('ffmpeg'):
                ydl_opts_download['postprocessors'] = [
                    {
                        'key': 'FFmpegThumbnailsConvertor',
                        'format': 'jpg',
                    },
                ]
            else:
                st.warning("⚠️ FFmpeg not found. Thumbnail conversion may fail.")

            # progress hook: called repeatedly during download; can raise DownloadCancelled to abort
            def progress_hook(d):
                # d is a dict with keys like 'status' and 'filename'
                if d.get('status') == 'downloading':
                    if st.session_state.get('stop_processing'):
                        # raise an exception to abort the download
                        raise DownloadCancelled()

            ydl_opts_download['progress_hooks'] = [progress_hook]

            try:
                with yt_dlp.YoutubeDL(ydl_opts_download) as ydl:
                    ydl.download([video_url])
                
                # B. Upload or Save Locally
                # Locate downloaded files in the specific temp subfolder
                found_dirs = glob.glob(os.path.join(temp_base_dir, "*"))

                if not found_dirs:
                    # Check if there are any files at all (maybe in subdirectories)
                    all_files = []
                    video_files = []
                    thumbnail_files = []
                    if os.path.exists(temp_base_dir):
                        for root, dirs, files in os.walk(temp_base_dir):
                            for file in files:
                                all_files.append(file)
                                # Check for video files (mp4, webm, etc.)
                                if file.lower().endswith(('.mp4', '.webm', '.mkv', '.avi', '.mov')):
                                    video_files.append(file)
                                # Check for thumbnail files (jpg, png, webp)
                                if file.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
                                    thumbnail_files.append(file)
                    
                    # If we have at least video or thumbnail, proceed (subtitles are optional)
                    if not video_files and not thumbnail_files:
                        error_msg = f"⚠️ Skipping {video_title}: No video or thumbnail files found."
                        st.warning(error_msg)
                        # Check if this might be a bot detection issue
                        if not cookies_file and not use_cookies_browser:
                            st.info("💡 Tip: YouTube may be blocking downloads. Add cookies in the sidebar to avoid bot detection.")
                        continue
                    else:
                        # We have at least video or thumbnail, continue with upload
                        found_dirs = [d for d in os.listdir(temp_base_dir) if os.path.isdir(os.path.join(temp_base_dir, d))]
                        if not found_dirs and all_files:
                            # Files exist but not in expected structure, create a dir and continue
                            os.makedirs(os.path.join(temp_base_dir, clean_title), exist_ok=True)
                            found_dirs = [os.path.join(temp_base_dir, clean_title)]
                        if not found_dirs:
                            continue

                # Build a list of files found for metadata
                uploaded_entries = []

                # Detect subtitle/transcript files (srt/vtt). We'll note presence in metadata.
                found_subtitles = []

                for root, dirs, files in os.walk(temp_base_dir):
                    for file in files:
                        local_file_path = os.path.join(root, file)
                        rel_path = os.path.relpath(local_file_path, temp_base_dir)
                        s3_key = f"yt_vid/{channel_name_slug}/{rel_path}"

                        # record subtitles if present
                        if file.lower().endswith(('.srt', '.vtt')):
                            found_subtitles.append(rel_path)

                        # Always upload to DigitalOcean
                        st.write(f"&nbsp;&nbsp;&nbsp;&nbsp;⬆️ Uploading: `{file}`")
                        ok = upload_file_to_space(s3, do_bucket, local_file_path, s3_key)
                        uploaded_entries.append({'name': file, 's3_key': s3_key, 'uploaded': ok})

                # Write JSON metadata for this video into the archive (and upload if requested)
                metadata = {
                    'url': video_url,
                    'id': video_id,
                    'title': video_title,
                    'description': video_description,
                    'channel_name': channel_name_slug,
                    'downloaded_at': datetime.utcnow().isoformat() + 'Z',
                    'files': uploaded_entries,
                    'transcripts': found_subtitles,
                    'destination': destination,
                }

                # Save JSON metadata temporarily then upload to DigitalOcean
                metadata_filename = f"{clean_title}_metadata.json"
                metadata_path = os.path.join(temp_base_dir, clean_title, metadata_filename)
                with open(metadata_path, 'w', encoding='utf-8') as jf:
                    json.dump(metadata, jf, ensure_ascii=False, indent=2)
                # upload metadata file to video folder
                upload_file_to_space(s3, do_bucket, metadata_path, f"yt_vid/{channel_name_slug}/{clean_title}/{metadata_filename}")
                # Also upload metadata file to common yt_jsons directory (directly, no subfolder)
                upload_file_to_space(s3, do_bucket, metadata_path, f"yt_jsons/{metadata_filename}")

            except DownloadCancelled:
                status_text.warning(f"⏹️ Download cancelled by user for: {video_title}")
                # Cleanup temp for this video and break the loop
                if os.path.exists(temp_base_dir):
                    shutil.rmtree(temp_base_dir)
                break
            except Exception as e:
                download_error = str(e)
                error_msg = f"❌ Error processing {video_title}: {download_error}"
                st.error(error_msg)
                # Check if it's a bot detection error
                if 'bot' in download_error.lower() or 'sign in' in download_error.lower() or 'cookies' in download_error.lower():
                    st.warning("🔒 YouTube bot detection triggered. Add cookies in the sidebar to fix this.")
                # Continue to next video instead of stopping
                continue

            # C. Cleanup Phase
            # Delete the temp contents for this video to save space
            shutil.rmtree(temp_base_dir)
            # Recreate for next loop
            os.makedirs(temp_base_dir, exist_ok=True)
        
        progress_bar.progress(1.0)
        status_text.success("🎉 All operations complete! Check your DigitalOcean Space.")
        
        # Final Cleanup
        if os.path.exists(temp_base_dir):
            shutil.rmtree(temp_base_dir)

# --- Single video flow ---
def process_and_upload_single(video_url, s3, bucket, channel_name_slug="single_video", destination="DigitalOcean", cookies_file=None, use_cookies_browser=False):
    """Download a single video URL and upload all generated files to the provided S3 client/bucket.

    Returns (success: bool, message: str)
    """
    temp_base_dir = "temp_downloads_single"
    if os.path.exists(temp_base_dir):
        shutil.rmtree(temp_base_dir)
    os.makedirs(temp_base_dir, exist_ok=True)

    # Get metadata first to determine title
    ydl_opts_meta = {
        'quiet': True,
        'ignoreerrors': True,
    }
    
    # Add cookies to metadata extraction if provided
    if cookies_file and os.path.exists(cookies_file):
        ydl_opts_meta['cookiefile'] = cookies_file
    elif use_cookies_browser:
        ydl_opts_meta['cookiesfrombrowser'] = ('chrome',)

    try:
        with yt_dlp.YoutubeDL(ydl_opts_meta) as ydl:
            info = ydl.extract_info(video_url, download=False)
            video_title = info.get('title', 'video') if info else 'video'
    except Exception as e:
        video_title = 'video'

    clean_title = clean_filename(video_title)

    ydl_opts_download = {
        'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best',
        'merge_output_format': 'mp4',
        'outtmpl': f'{temp_base_dir}/{clean_title}/%(title)s.%(ext)s',
        'writethumbnail': True,
        # Subtitles are optional - download will continue even if subtitles are not available
        'writesubtitles': True,
        'writeautomaticsub': True,
        'subtitleslangs': ['en'],
        'subtitlesformat': 'srt',
        'skip_download': False,  # Ensure video is always downloaded
        'restrictfilenames': True,
        'quiet': False,
        'no_warnings': False,
        'ignoreerrors': True,  # Set to True so subtitle failures don't block video download
    }
    
    # Add cookie support
    if cookies_file and os.path.exists(cookies_file):
        ydl_opts_download['cookiefile'] = cookies_file
    elif use_cookies_browser:
        ydl_opts_download['cookiesfrombrowser'] = ('chrome',)
    
    # Add postprocessors only if FFmpeg is available
    if shutil.which('ffmpeg'):
        ydl_opts_download['postprocessors'] = [
            {
                'key': 'FFmpegThumbnailsConvertor',
                'format': 'jpg',
            },
        ]
    # progress hook for single-video path as well
    def progress_hook_single(d):
        if d.get('status') == 'downloading' and st.session_state.get('stop_processing'):
            raise DownloadCancelled()
    ydl_opts_download['progress_hooks'] = [progress_hook_single]

    try:
        with yt_dlp.YoutubeDL(ydl_opts_download) as ydl:
            ydl.download([video_url])
    except Exception as e:
        return False, f"Download failed: {e}"

    # Upload files to DigitalOcean
    any_uploaded = False
    uploaded_entries = []
    for root, dirs, files in os.walk(temp_base_dir):
        for file in files:
            local_file_path = os.path.join(root, file)
            rel_path = os.path.relpath(local_file_path, temp_base_dir)
            s3_key = f"yt_vid/{channel_name_slug}/{rel_path}"
            try:
                # Always upload to DigitalOcean
                s3.upload_file(local_file_path, bucket, s3_key)
                uploaded_entries.append({'name': file, 's3_key': s3_key, 'uploaded': True})
                any_uploaded = True
            except Exception as e:
                return False, f"Upload/Save failed for {file}: {e}"

    # Write metadata JSON and upload it to DigitalOcean (before cleanup)
    metadata = {
        'url': video_url,
        'id': None,
        'title': video_title,
        'description': '',
        'channel_name': channel_name_slug,
        'downloaded_at': datetime.utcnow().isoformat() + 'Z',
        'files': uploaded_entries,
        'destination': destination,
    }
    metadata_filename = f"{clean_title}_metadata.json"
    # Ensure the directory exists for metadata
    metadata_dir = os.path.join(temp_base_dir, clean_title)
    os.makedirs(metadata_dir, exist_ok=True)
    metadata_path = os.path.join(metadata_dir, metadata_filename)
    with open(metadata_path, 'w', encoding='utf-8') as jf:
        json.dump(metadata, jf, ensure_ascii=False, indent=2)
    try:
        # Upload metadata file to video folder
        s3.upload_file(metadata_path, bucket, f"yt_vid/{channel_name_slug}/{clean_title}/{metadata_filename}")
        # Also upload metadata file to common yt_jsons directory (directly, no subfolder)
        s3.upload_file(metadata_path, bucket, f"yt_jsons/{metadata_filename}")
    except Exception:
        pass

    # Cleanup
    try:
        shutil.rmtree(temp_base_dir)
    except Exception:
        pass

    if any_uploaded:
        return True, "Upload/Save completed"
    else:
        return False, "No files uploaded/saved (download may have failed)"


if single_video_url and st.button("Download & Upload Video"):
    if not single_video_url.strip():
        st.error("Please enter a video URL.")
    else:
        # validate credentials
        if not do_access_key or not do_secret_key or not do_bucket:
            st.error("DigitalOcean credentials or bucket missing. Please set env vars or fill the sidebar.")
        else:
            with st.spinner("Connecting to DigitalOcean Spaces..."):
                try:
                    s3 = get_s3_client(do_access_key, do_secret_key, do_region, do_endpoint)
                    try:
                        s3.list_buckets()
                    except Exception as sub_e:
                        msg = str(sub_e)
                        if 'AccessDenied' in msg or '403' in msg:
                            st.warning("⚠️ Listing buckets is denied by policy; proceeding. Uploads may still succeed if the key has access to the target bucket.")
                        else:
                            st.error(f"Could not connect to DigitalOcean: {sub_e}")
                            st.stop()
                except Exception as e:
                    st.error(f"Could not create S3 client: {e}")
                    st.stop()

            status = st.empty()
            progress = st.progress(0.0)
            status.text("Starting download...")
            success, msg = process_and_upload_single(single_video_url, s3, do_bucket, channel_name_slug="single_videos", destination=destination, cookies_file=cookies_file if cookies_file else None, use_cookies_browser=use_cookies_browser)
            progress.progress(1.0)
            if success:
                status.success("✅ " + msg)
            else:
                status.error("❌ " + msg)