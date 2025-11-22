import os
import json
import tempfile
import re
import warnings
from typing import Dict, Any, Optional
from flask import Flask, request, jsonify
from celery import Celery
from youtube_transcript_api import YouTubeTranscriptApi
from openai import OpenAI
from supabase import create_client, Client
from pydub import AudioSegment
import shutil
from dotenv import load_dotenv
from helper import teacher_student_extraction, generate_audio_script

# Suppress Celery root user warning for containerized environments (Railway, Docker, etc.)
# In containerized environments, running as root is common and acceptable
warnings.filterwarnings("ignore", message=".*superuser privileges.*")
warnings.filterwarnings("ignore", message=".*running the worker with superuser.*")
warnings.filterwarnings("ignore", message=".*You're running the worker with superuser.*")
warnings.filterwarnings("ignore", category=UserWarning, module="celery.platforms")


load_dotenv()
app = Flask(__name__)

# Configure Celery with Redis
broker_url = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")
result_backend = os.environ.get("CELERY_RESULT_BACKEND", "redis://localhost:6379/0")

# Debug: Print broker URL (remove in production)
if os.environ.get("FLASK_DEBUG") == "1":
    print(f"Celery Broker URL: {broker_url}")
    print(f"Celery Result Backend: {result_backend}")

# Create Celery instance with explicit Redis configuration
celery = Celery(
    app.import_name,
    broker=broker_url,
    backend=result_backend,
)

# Update Celery configuration explicitly - this ensures Redis is used, not RabbitMQ
celery.conf.broker_url = broker_url
celery.conf.result_backend = result_backend
celery.conf.task_serializer = "json"
celery.conf.accept_content = ["json"]
celery.conf.result_serializer = "json"
celery.conf.timezone = "UTC"
celery.conf.enable_utc = True

# Suppress root user warning for containerized environments (Railway, Docker, etc.)
# In containerized environments, running as root is common and acceptable
celery.conf.worker_hijack_root_logger = False
celery.conf.worker_disable_rate_limits = True


def setup_ffmpeg_for_pydub():
    """Configure FFmpeg path for pydub."""
    ffmpeg_paths = [
        "/usr/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
        "/opt/bin/ffmpeg",
        "ffmpeg",
    ]

    ffmpeg_path = None
    for path in ffmpeg_paths:
        if shutil.which(path) or (os.path.exists(path) and os.access(path, os.X_OK)):
            ffmpeg_path = path
            break

    if not ffmpeg_path:
        ffmpeg_path = shutil.which("ffmpeg")

    if ffmpeg_path:
        AudioSegment.converter = ffmpeg_path
        AudioSegment.ffmpeg = ffmpeg_path
        AudioSegment.ffprobe = (
            ffmpeg_path.replace("ffmpeg", "ffprobe") if "ffmpeg" in ffmpeg_path else shutil.which("ffprobe")
        )

    return ffmpeg_path


FFMPEG_PATH = setup_ffmpeg_for_pydub()


def fetch_youtube_transcript(video_id: str):
    """
    Fetch YouTube transcript using the transcript API.
    Returns a list of transcript items (either dicts or FetchedTranscriptSnippet objects).
    """
    ytt_api = YouTubeTranscriptApi()
    return ytt_api.fetch(video_id)


def extract_text_from_transcript_item(item):
    """
    Extract text from a transcript item.
    Handles both dict format and FetchedTranscriptSnippet objects.
    """
    if isinstance(item, dict):
        return item.get("text", "")
    else:
        # FetchedTranscriptSnippet object - use attribute access
        return getattr(item, "text", "")


def chunk_text(text: str, max_chunk_size: int = 4000) -> list:
    """Chunk text into smaller pieces for TTS."""
    chunks = []

    if len(text) <= max_chunk_size:
        return [text]

    paragraphs = text.split("\n\n")
    current_chunk = ""

    for paragraph in paragraphs:
        if current_chunk and len(current_chunk) + len(paragraph) + 2 > max_chunk_size:
            chunks.append(current_chunk.strip())
            current_chunk = paragraph
        else:
            if current_chunk:
                current_chunk += "\n\n" + paragraph
            else:
                current_chunk = paragraph

    if len(current_chunk) > max_chunk_size:
        sentences = re.split(r"([.!?]\s+)", current_chunk)
        sentences = [
            sentences[i] + (sentences[i + 1] if i + 1 < len(sentences) else "")
            for i in range(0, len(sentences), 2)
            if sentences[i].strip()
        ]

        temp_chunk = ""
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue

            if temp_chunk and len(temp_chunk) + len(sentence) + 2 > max_chunk_size:
                chunks.append(temp_chunk.strip())
                temp_chunk = sentence
            else:
                if temp_chunk:
                    temp_chunk += " " + sentence
                else:
                    temp_chunk = sentence

        if temp_chunk:
            chunks.append(temp_chunk.strip())
    else:
        if current_chunk:
            chunks.append(current_chunk.strip())

    return chunks


@celery.task
def process_video_transcript(id: str, video_id: str):
    """
    Background task that:
    1. Fetches transcript
    2. Summarizes it
    3. Creates audio snippet
    4. Uploads to Supabase storage
    5. Saves URL to Supabase table
    """
    try:
        # Initialize Supabase client
        supabase_url = os.environ.get("SUPABASE_URL")
        supabase_key = os.environ.get("SUPABASE_SECRET_KEY")
        table_name = os.environ.get("SUPABASE_TABLE_NAME", "afy_records")
        storage_bucket = os.environ.get("SUPABASE_STORAGE_BUCKET", "proofs")

        if not supabase_url or not supabase_key:
            raise Exception("Supabase credentials not configured")

        supabase: Client = create_client(supabase_url, supabase_key)

        # Fetch transcript
        transcript = fetch_youtube_transcript(video_id)

        # Combine transcript into single text
        # Handle both dict format and FetchedTranscriptSnippet objects
        transcript_text = " ".join([extract_text_from_transcript_item(item) for item in transcript])

        # Initialize OpenAI client
        openai_api_key = os.environ.get("OPENAI_API_KEY")
        if not openai_api_key:
            raise Exception("OPENAI_API_KEY not configured")

        openai_client = OpenAI(api_key=openai_api_key)

        try:
            # Use teacher-student pattern to extract content (removes redundancy, doesn't summarize)
            extracted_content = teacher_student_extraction(transcript_text, openai_client)

            # Generate audio script from extracted content
            audio_script = generate_audio_script(extracted_content, openai_client)
        except Exception as e:
            ## Update status in database to failed
            supabase.table(table_name).update({"status": "failed", "error": str(e)}).eq("id", id).execute()
            raise Exception(f"Failed to extract content: {str(e)}")

        # Generate audio from script
        max_chunk_size = int(os.environ.get("TTS_MAX_CHUNK_SIZE", "4000"))
        chunks = chunk_text(audio_script, max_chunk_size)

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp_file:
            tmp_file_path = tmp_file.name

        try:
            if len(chunks) == 1:
                # Single chunk
                tts_response = openai_client.audio.speech.create(
                    model=os.environ.get("OPENAI_TTS_MODEL", "tts-1"),
                    voice=os.environ.get("OPENAI_TTS_VOICE", "alloy"),
                    input=chunks[0],
                )
                tts_response.stream_to_file(tmp_file_path)
            else:
                # Multiple chunks - generate and combine
                temp_audio_files = []
                try:
                    for i, chunk in enumerate(chunks):
                        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp_chunk_file:
                            chunk_path = tmp_chunk_file.name
                            temp_audio_files.append(chunk_path)

                        chunk_response = openai_client.audio.speech.create(
                            model=os.environ.get("OPENAI_TTS_MODEL", "tts-1"),
                            voice=os.environ.get("OPENAI_TTS_VOICE", "alloy"),
                            input=chunk,
                        )
                        chunk_response.stream_to_file(chunk_path)

                    if not FFMPEG_PATH:
                        raise Exception("FFmpeg not found. Required for combining audio chunks.")

                    combined_audio = AudioSegment.empty()
                    for chunk_file in temp_audio_files:
                        audio_segment = AudioSegment.from_mp3(chunk_file)
                        combined_audio += audio_segment
                        combined_audio += AudioSegment.silent(duration=200)  # 200ms pause

                    combined_audio.export(tmp_file_path, format="mp3")
                finally:
                    for chunk_file in temp_audio_files:
                        if os.path.exists(chunk_file):
                            os.remove(chunk_file)

            # Upload to Supabase storage
            audio_filename = f"summary_{id}.mp3"

            with open(tmp_file_path, "rb") as audio_file:
                audio_data = audio_file.read()
                # Try to upload, if file exists, remove it first then upload
                try:
                    # Try to remove existing file if it exists
                    try:
                        supabase.storage.from_(storage_bucket).remove([audio_filename])
                    except:
                        pass  # File doesn't exist, which is fine

                    # Upload the new file
                    supabase.storage.from_(storage_bucket).upload(
                        audio_filename,
                        audio_data,
                        file_options={"content-type": "audio/mpeg"},
                    )
                except Exception as upload_error:
                    # If upload fails, raise the error
                    raise Exception(f"Failed to upload audio to Supabase storage: {str(upload_error)}")

            # Get public URL
            audio_url = supabase.storage.from_(storage_bucket).get_public_url(audio_filename)

            # Save to Supabase table
            record_data = {
                "id": id,
                "audio_transcript": transcript_text,
                "summary": extracted_content,  # This is now the extracted content (redundancy removed)
                "summary_audio_script": audio_script,
                "audio_summary_url": audio_url,
                "status": "completed",
            }

            # Check if record exists, update or insert
            existing = supabase.table(table_name).select("*").eq("id", id).execute()

            if existing.data and len(existing.data) > 0:
                supabase.table(table_name).update(record_data).eq("id", id).execute()
            else:
                supabase.table(table_name).insert(record_data).execute()

            return {"success": True, "id": id, "audio_url": audio_url, "summary": extracted_content}

        finally:
            # Clean up temporary file
            if os.path.exists(tmp_file_path):
                os.remove(tmp_file_path)

    except Exception as e:
        # Update status in database if possible
        try:
            supabase_url = os.environ.get("SUPABASE_URL")
            supabase_key = os.environ.get("SUPABASE_SECRET_KEY")
            table_name = os.environ.get("SUPABASE_TABLE_NAME", "afy_records")

            if supabase_url and supabase_key:
                supabase: Client = create_client(supabase_url, supabase_key)
                supabase.table(table_name).update({"status": "failed", "error": str(e)}).eq(
                    "video_id", video_id
                ).execute()
        except:
            pass

        raise Exception(f"Failed to process video transcript: {str(e)}")


@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint."""
    return jsonify({"status": "healthy"}), 200


@app.route("/transcript/<id>", methods=["POST"])
def process_transcript(id: str):
    """
    Endpoint to process YouTube video transcript.

    Args:
        id: Supabase record ID

    Returns:
        JSON response with job status
    """
    try:
        # Validate video_id
        if not id:
            return jsonify({"error": "Invalid Supabase record ID"}), 400

        supabase_url = os.environ.get("SUPABASE_URL")
        supabase_key = os.environ.get("SUPABASE_SECRET_KEY")
        table_name = os.environ.get("SUPABASE_TABLE_NAME", "afy_records")
        storage_bucket = os.environ.get("SUPABASE_STORAGE_BUCKET", "proofs")

        if not supabase_url or not supabase_key:
            raise Exception("Supabase credentials not configured")

        supabase: Client = create_client(supabase_url, supabase_key)

        existing = supabase.table(table_name).select("*").eq("id", id).execute()

        if not existing.data or len(existing.data) == 0:
            return jsonify({"error": "Supabase record not found"}), 404

        video_url = existing.data[0]["url"]
        if not video_url:
            return jsonify({"error": "Video URL not found"}), 404

        video_id = video_url.split("&")[0].split("?v=")[1]
        print(video_id)

        # Check if transcript is available
        try:
            fetch_youtube_transcript(video_id)
        except Exception as e:
            return jsonify({"error": "Transcript not available for this video", "details": str(e)}), 404

        # Start background job
        task = process_video_transcript.delay(id, video_id)

        return jsonify({"message": "Transcript processing started", "id": id, "task_id": task.id}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/task/<task_id>", methods=["GET"])
def get_task_status(task_id: str):
    """Get the status of a background task."""
    try:
        task = celery.AsyncResult(task_id)

        if task.state == "PENDING":
            response = {"state": task.state, "status": "Task is waiting to be processed"}
        elif task.state == "PROGRESS":
            response = {
                "state": task.state,
                "status": "Task is being processed",
                "current": task.info.get("current", 0),
                "total": task.info.get("total", 1),
            }
        elif task.state == "SUCCESS":
            response = {"state": task.state, "status": "Task completed successfully", "result": task.result}
        else:
            response = {"state": task.state, "status": str(task.info)}

        return jsonify(response), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
