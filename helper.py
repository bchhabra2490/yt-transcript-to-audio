import os
from openai import OpenAI
from typing import List, Dict


def teacher_analyze_transcript(
    transcript_text: str, openai_client: OpenAI, extracted_content: str = ""
) -> Dict[str, str]:
    """
    Teacher LLM: Analyzes the transcript and provides guidance on what should be extracted.
    Identifies main topics and guides the extraction process to ensure all topics are covered.

    Args:
        transcript_text: The full transcript text
        openai_client: Initialized OpenAI client
        extracted_content: Previously extracted content (for iterative refinement)

    Returns:
        Dictionary with 'topics' (main topics identified) and 'guidance' (extraction guidance)
    """
    if extracted_content:
        # Iterative refinement: teacher reviews what's been extracted and guides what's missing
        teacher_prompt = f"""You are a teacher guiding a student to extract content from a video transcript. 
The student has already extracted some content. Your job is to:
1. Review what has been extracted
2. Identify what main topics or important content is still missing
3. Provide specific guidance on what else should be extracted
4. Explicitly state if all main topics are now covered

Original Transcript:
{transcript_text}

Already Extracted Content:
{extracted_content}

Please provide:
1. A list of main topics that should be covered (identify any missing topics)
2. Specific guidance on what content from the transcript should be extracted next
3. Point out any redundancy that should be removed (same information repeated multiple times)
4. Explicitly state: "ALL TOPICS ARE COVERED" if no important content is missing, or list what's missing

Focus on extraction, NOT summarization. The goal is to keep the actual content but remove redundancy.
IMPORTANT: If all main topics are covered, explicitly state "ALL TOPICS ARE COVERED" at the beginning of your response."""
    else:
        # Initial analysis: teacher identifies main topics and provides initial guidance
        teacher_prompt = f"""You are a teacher guiding a student to extract content from a video transcript. 
Your job is to analyze the transcript and provide guidance on what should be extracted.

Transcript:
{transcript_text}

Please provide:
1. A comprehensive list of all main topics discussed in the transcript
2. Specific guidance on what content should be extracted for each topic
3. Identify any redundant or repeated information that should be consolidated
4. Ensure we cover all main topics without summarizing - we want to extract the actual content but remove redundancy

Focus on extraction, NOT summarization. The goal is to keep the actual content but remove redundancy."""

    teacher_response = openai_client.chat.completions.create(
        model=os.environ.get("OPENAI_MODEL", "gpt-4.1"),
        messages=[
            {
                "role": "system",
                "content": "You are an expert teacher who analyzes video transcripts and provides clear, structured guidance on extracting content. You focus on identifying main topics and ensuring comprehensive coverage without summarizing.",
            },
            {"role": "user", "content": teacher_prompt},
        ],
        temperature=0.7,
    )

    teacher_guidance = teacher_response.choices[0].message.content

    # Parse the response to extract topics and guidance
    # The teacher response should contain both topics and guidance
    return {"guidance": teacher_guidance, "raw_response": teacher_guidance}


def student_extract_content(transcript_text: str, teacher_guidance: str, openai_client: OpenAI) -> str:
    """
    Student: Extracts content from the transcript based on teacher's guidance.
    Removes redundancy but keeps actual content (does not summarize).

    Args:
        transcript_text: The full transcript text
        teacher_guidance: Guidance from the teacher LLM
        openai_client: Initialized OpenAI client

    Returns:
        Extracted content as a string (redundancy removed, but not summarized)
    """
    student_prompt = f"""You are a student extracting content from a video transcript based on your teacher's guidance.

Teacher's Guidance:
{teacher_guidance}

Original Transcript:
{transcript_text}

Your task:
1. Extract content based on the teacher's guidance
2. Remove redundancy - if the same information appears multiple times, keep only the best/most complete version
3. DO NOT summarize - keep the actual content, just remove duplicates and redundancy
4. Organize the extracted content by main topics
5. Preserve important details, examples, and specific information
6. Keep the content in a natural, readable format

Remember: You are EXTRACTING and DEDUPLICATING, not summarizing. Keep the actual content but remove redundancy."""

    student_response = openai_client.chat.completions.create(
        model=os.environ.get("OPENAI_MODEL", "gpt-4.1"),
        messages=[
            {
                "role": "system",
                "content": "You are a diligent student who extracts content from transcripts based on teacher guidance. You remove redundancy and duplicates but preserve all actual content without summarizing.",
            },
            {"role": "user", "content": student_prompt},
        ],
        temperature=0.7,
    )

    return student_response.choices[0].message.content


def teacher_student_extraction(transcript_text: str, openai_client: OpenAI, max_iterations: int = 3) -> str:
    """
    Teacher-Student Pattern: Iterative process where teacher guides extraction and student extracts.
    Continues until all main topics are covered.

    Args:
        transcript_text: The full transcript text
        openai_client: Initialized OpenAI client
        max_iterations: Maximum number of teacher-student iterations (default: 3)

    Returns:
        Final extracted content with redundancy removed
    """
    extracted_content = ""

    # First iteration: Teacher analyzes and provides initial guidance
    teacher_result = teacher_analyze_transcript(transcript_text, openai_client, extracted_content="")
    extracted_content = student_extract_content(transcript_text, teacher_result["guidance"], openai_client)

    # Iterative refinement: Teacher reviews and guides what's missing
    for iteration in range(1, max_iterations):
        teacher_result = teacher_analyze_transcript(transcript_text, openai_client, extracted_content)

        # Check if teacher indicates we're done (all topics covered)
        guidance_lower = teacher_result["guidance"].lower()
        completion_indicators = [
            "all topics are covered",  # Explicit statement we ask for
            "no missing topics",
            "all main topics",
            "comprehensive coverage",
            "complete coverage",
            "nothing more to extract",
            "all important content",
            "no important content is missing",
        ]

        # Check if teacher explicitly states completion (especially at the beginning)
        if "all topics are covered" in guidance_lower[:200].lower():  # Check first 200 chars for explicit statement
            break
        elif any(indicator in guidance_lower for indicator in completion_indicators[1:]):  # Check other indicators
            break

        # Student extracts additional content based on teacher's feedback
        additional_content = student_extract_content(transcript_text, teacher_result["guidance"], openai_client)

        # Merge the additional content with existing content
        # Use teacher to help merge and remove any new redundancy
        merge_prompt = f"""Merge the following extracted content pieces, removing any redundancy:

Existing Extracted Content:
{extracted_content}

Additional Extracted Content:
{additional_content}

Please merge them by:
1. Combining content on the same topics
2. Removing any redundancy between the two pieces
3. Ensuring all main topics are covered
4. Keeping actual content (not summarizing)
5. Organizing by main topics

Return the merged content."""

        merge_response = openai_client.chat.completions.create(
            model=os.environ.get("OPENAI_MODEL", "gpt-4.1"),
            messages=[
                {
                    "role": "system",
                    "content": "You merge extracted content pieces, removing redundancy while preserving all actual content.",
                },
                {"role": "user", "content": merge_prompt},
            ],
            temperature=0.7,
        )

        extracted_content = merge_response.choices[0].message.content

    return extracted_content


def generate_audio_script(extracted_content: str, openai_client: OpenAI) -> str:
    """
    Generate an audio script from the extracted content.
    Creates a script that is clear, engaging, and suitable for text-to-speech.

    Args:
        extracted_content: The extracted content (redundancy removed, not summarized)
        openai_client: Initialized OpenAI client

    Returns:
        The audio script as a string
    """
    audio_script_prompt = f"""Based on the following extracted content, create an audio script that is clear, engaging, and suitable for text-to-speech.
        
Extracted Content:
{extracted_content}

Please create an audio script that:
- Flows naturally when spoken
- Maintains all the important information
- Is engaging and clear
- Is suitable for text-to-speech conversion
- Do not include any other text than the audio script.
- Add this text at the beginning of the audio script: "You are listening this on youtube-summed.com."
- Add this text at the end of the audio script: "Thank you for listening. You can find more videos like this at youtube-summed.com."
"""

    audio_script_response = openai_client.chat.completions.create(
        model=os.environ.get("OPENAI_MODEL", "gpt-4.1"),
        messages=[
            {"role": "system", "content": "You are an expert at creating audio scripts from extracted content."},
            {"role": "user", "content": audio_script_prompt},
        ],
        temperature=0.7,
    )

    return audio_script_response.choices[0].message.content
