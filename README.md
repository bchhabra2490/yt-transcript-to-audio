# YouTube Video Transcript API

A Flask application that processes YouTube video transcripts, summarizes them using OpenAI, generates audio snippets, and uploads them to Supabase storage.

## Features

- Fetches YouTube video transcripts
- Summarizes transcripts using OpenAI GPT-4
- Generates audio snippets from summaries using OpenAI TTS
- Uploads audio files to Supabase storage
- Saves audio URLs to Supabase database
- Background job processing with Celery

## Prerequisites

- Python 3.8+
- Redis (for Celery broker and result backend)
- FFmpeg (for audio processing)
- Supabase account with:
  - Storage bucket configured
  - Database table created
- OpenAI API key

## Installation

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Install FFmpeg:
```bash
# macOS
brew install ffmpeg

# Ubuntu/Debian
sudo apt-get install ffmpeg

# Windows
# Download from https://ffmpeg.org/download.html
```

3. Set up environment variables (create a `.env` file):
```env
# Flask Configuration
FLASK_ENV=development
FLASK_DEBUG=1

# Celery Configuration
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0

# Supabase Configuration
SUPABASE_URL=your_supabase_url
SUPABASE_SECRET_KEY=your_supabase_secret_key
SUPABASE_TABLE_NAME=afy_records
SUPABASE_STORAGE_BUCKET=proofs

# OpenAI Configuration
OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=gpt-4
OPENAI_TTS_MODEL=tts-1
OPENAI_TTS_VOICE=alloy
TTS_MAX_CHUNK_SIZE=4000
```

## Database Schema

Create a table in Supabase with the following columns:
- `video_id` (text, primary key)
- `transcript` (text)
- `summary` (text)
- `audio_script` (text)
- `audio_url` (text)
- `status` (text)
- `task_id` (text, nullable)
- `error` (text, nullable)

## Running the Application

1. Start Redis:
```bash
redis-server
```

2. Start Celery worker (in a separate terminal):
```bash
# Make sure you're in the transcript-api directory and have activated your virtual environment
celery -A app.celery worker --loglevel=info

# If the above doesn't work, try:
celery -A app worker --loglevel=info
```

**Note:** If you see connection errors, make sure:
- Redis is running: `redis-server` or `redis-cli ping` (should return PONG)
- Your `.env` file has `CELERY_BROKER_URL=redis://localhost:6379/0` set correctly

3. Start Flask application:
```bash
python main.py
# or
flask run
```

## API Endpoints

### Health Check
```
GET /health
```
Returns the health status of the API.

### Process Transcript
```
POST /transcript/<video_id>
```
Starts processing a YouTube video transcript.

**Example:**
```bash
curl -X POST http://localhost:5000/transcript/dQw4w9WgXcQ
```

**Response:**
```json
{
  "message": "Transcript processing started",
  "video_id": "dQw4w9WgXcQ",
  "task_id": "abc123...",
  "status_url": "/task/abc123..."
}
```

### Get Task Status
```
GET /task/<task_id>
```
Get the status of a background processing task.

**Response:**
```json
{
  "state": "SUCCESS",
  "status": "Task completed successfully",
  "result": {
    "success": true,
    "video_id": "dQw4w9WgXcQ",
    "audio_url": "https://...",
    "summary": "..."
  }
}
```

## Project Structure

```
transcript-api/
├── app.py              # Main Flask application
├── main.py             # Application entry point
├── celery_worker.py    # Celery worker entry point
├── requirements.txt    # Python dependencies
└── README.md          # This file
```

## Notes

- The application uses Celery for background job processing
- Audio files are temporarily stored locally during processing, then uploaded to Supabase
- The YouTube Transcript API requires that the video has transcripts available
- OpenAI TTS has a character limit per request, so long scripts are automatically chunked

