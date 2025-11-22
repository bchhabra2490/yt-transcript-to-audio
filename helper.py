import os
from openai import OpenAI


def generate_extraction_plan(transcript_text: str, openai_client: OpenAI) -> str:
    """
    Step 1: Generate an extraction plan for the transcript.
    Creates a structured plan identifying main topics, key points, important details,
    specific excerpts to keep, and conclusions.

    Args:
        transcript_text: The full transcript text
        openai_client: Initialized OpenAI client

    Returns:
        The extraction plan as a string
    """
    extraction_plan_prompt = f"""You are an expert at analyzing video transcripts. Given the following transcript, create a structured plan to extract the main points and key information.

Transcript:
{transcript_text}

Please create a detailed plan that identifies:
1. The main topics discussed
2. Key points for each topic
3. Important details or examples mentioned
4. Specific excerpts or quotes that should be kept in the summary
5. Any conclusions or takeaways

Format your plan as a clear, structured outline that can be used to create a comprehensive summary. Be specific about which excerpts from the transcript should be included."""

    extraction_plan_response = openai_client.chat.completions.create(
        model=os.environ.get("OPENAI_MODEL", "gpt-4.1"),
        messages=[
            {
                "role": "system",
                "content": "You are an expert content analyst who creates detailed extraction plans from video transcripts.",
            },
            {"role": "user", "content": extraction_plan_prompt},
        ],
        temperature=0.7,
    )

    return extraction_plan_response.choices[0].message.content


def generate_summary(transcript_text: str, extraction_plan: str, openai_client: OpenAI) -> str:
    """
    Step 2: Generate a summary based on the extraction plan.
    Creates a comprehensive, well-structured summary that follows the extraction plan.

    Args:
        transcript_text: The full transcript text
        extraction_plan: The extraction plan from step 1
        openai_client: Initialized OpenAI client

    Returns:
        The generated summary as a string
    """
    summary_prompt = f"""Based on the following transcript and extraction plan, create a comprehensive, well-structured summary that captures all the main points and key information.

Extraction Plan:
{extraction_plan}

Transcript:
{transcript_text}

Please create a clear, concise summary that:
- Follows the extraction plan you created
- Covers all main topics discussed
- Includes key points and important details
- Incorporates the specific excerpts identified in the plan
- Is well-organized and easy to read
- Maintains the essential information while being concise"""

    summary_response = openai_client.chat.completions.create(
        model=os.environ.get("OPENAI_MODEL", "gpt-4.1"),
        messages=[
            {
                "role": "system",
                "content": "You are an expert at creating comprehensive summaries from video transcripts based on extraction plans.",
            },
            {"role": "user", "content": summary_prompt},
        ],
        temperature=0.7,
    )

    return summary_response.choices[0].message.content


def generate_audio_script(summary: str, openai_client: OpenAI) -> str:
    """
    Generate an audio script from the summary.
    Creates a script that is clear, engaging, and suitable for text-to-speech.

    Args:
        summary: The generated summary
        openai_client: Initialized OpenAI client

    Returns:
        The audio script as a string
    """
    audio_script_prompt = f"""Based on the following summary, create an audio script that is clear, engaging, and suitable for text-to-speech.
        
Summary:
{summary}

Please create an audio script that flows naturally when spoken."""

    audio_script_response = openai_client.chat.completions.create(
        model=os.environ.get("OPENAI_MODEL", "gpt-4"),
        messages=[
            {"role": "system", "content": "You are an expert at creating audio scripts from summaries."},
            {"role": "user", "content": audio_script_prompt},
        ],
        temperature=0.7,
    )

    return audio_script_response.choices[0].message.content
