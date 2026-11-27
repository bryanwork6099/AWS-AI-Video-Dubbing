import json
import logging
import os

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

BUCKET_NAME = os.environ["BUCKET_NAME"]
REGION = os.environ.get("AWS_REGION", "ap-southeast-1")
MODEL_ID = os.environ["BEDROCK_MODEL_ID"]
TARGET_LANGUAGE = os.environ.get("TARGET_LANGUAGE", "Japanese")

s3 = boto3.client("s3", region_name=REGION)
bedrock = boto3.client("bedrock-runtime", region_name=REGION)
polly = boto3.client("polly", region_name=REGION)
ecs = boto3.client("ecs", region_name=REGION)
transcribe = boto3.client("transcribe", region_name=REGION)

ECS_CLUSTER = os.environ["ECS_CLUSTER"]
ECS_TASK_DEFINITION = os.environ["ECS_TASK_DEFINITION"]

ECS_SUBNETS = [
    subnet.strip()
    for subnet in os.environ["ECS_SUBNETS"].split(",")
    if subnet.strip()
]

ECS_SECURITY_GROUP = os.environ["ECS_SECURITY_GROUP"]
POLLY_VOICE_ID = os.environ.get("POLLY_VOICE_ID", "Kazuha")


# --------------------------------------------------
# S3 JSON Operations
# --------------------------------------------------

def load_json_from_s3(key):

    response = s3.get_object(
        Bucket=BUCKET_NAME,
        Key=key
    )

    content = response["Body"].read().decode("utf-8")

    return json.loads(content)


def save_json_to_s3(key, data):

    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=key,
        Body=json.dumps(
            data,
            ensure_ascii=False,
            indent=2
        ).encode("utf-8"),
        ContentType="application/json"
    )


# --------------------------------------------------
# Source Language Validation
# --------------------------------------------------

def validate_source_language(job_name):

    response = transcribe.get_transcription_job(
        TranscriptionJobName=job_name
    )

    job = response["TranscriptionJob"]

    detected_language = job.get("LanguageCode")
    confidence = job.get("IdentifiedLanguageScore")

    logger.info(
        "Detected source language: %s | Confidence: %s",
        detected_language,
        confidence
    )

    # Accept English language variants.
    is_english = (
        isinstance(detected_language, str)
        and detected_language.split("-")[0].lower() == "en"
    )

    return {
        "is_english": is_english,
        "language_code": detected_language,
        "confidence": confidence
    }


# --------------------------------------------------
# Translation Using Amazon Bedrock
# --------------------------------------------------

def translate_text(text):

    prompt = f"""
Translate the following English transcript into {TARGET_LANGUAGE}.

Requirements:
- Preserve the original meaning and conversational tone.
- Use natural, fluent spoken {TARGET_LANGUAGE}.
- Preserve technical terms, product names, and proper nouns.
- Do not summarize, omit, or add information.
- Return only the translated text.
- Do not include explanations or quotation marks.

English transcript:
{text}
"""

    response = bedrock.converse(
        modelId=MODEL_ID,
        messages=[
            {
                "role": "user",
                "content": [
                    {"text": prompt}
                ]
            }
        ],
        inferenceConfig={
            "maxTokens": 2000,
        }
    )

    translated_text = (
        response["output"]["message"]["content"][0]["text"].strip()
    )

    if not translated_text:
        raise RuntimeError("Bedrock returned an empty translation")

    return translated_text


# --------------------------------------------------
# Japanese Speech Generation Using Amazon Polly
# --------------------------------------------------

def synthesize_speech(text, job_name):

    logger.info(
        "Generating Japanese speech using Polly voice %s",
        POLLY_VOICE_ID
    )

    response = polly.synthesize_speech(
        Text=text,
        OutputFormat="mp3",
        VoiceId=POLLY_VOICE_ID,
        Engine="neural",
        LanguageCode="ja-JP"
    )

    audio_key = f"audio/{job_name}.mp3"

    audio_stream = response["AudioStream"]

    try:
        audio_data = audio_stream.read()
    finally:
        audio_stream.close()

    if not audio_data:
        raise RuntimeError("Polly returned empty audio")

    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=audio_key,
        Body=audio_data,
        ContentType="audio/mpeg"
    )

    logger.info(
        "Japanese speech saved to s3://%s/%s (%s bytes)",
        BUCKET_NAME,
        audio_key,
        len(audio_data)
    )

    return audio_key


# --------------------------------------------------
# Start FFmpeg Processing on ECS Fargate
# --------------------------------------------------

def start_ffmpeg_task(job_name, input_key, audio_key):

    output_key = f"finished/{job_name}.mp4"

    logger.info(
        "Starting ECS Fargate task for job %s",
        job_name
    )

    response = ecs.run_task(
        cluster=ECS_CLUSTER,
        taskDefinition=ECS_TASK_DEFINITION,
        launchType="FARGATE",
        count=1,
        platformVersion="LATEST",
        networkConfiguration={
            "awsvpcConfiguration": {
                "subnets": ECS_SUBNETS,
                "securityGroups": [ECS_SECURITY_GROUP],
                "assignPublicIp": "ENABLED"
            }
        },
        overrides={
            "containerOverrides": [
                {
                    "name": "ffmpeg-processor",
                    "environment": [
                        {
                            "name": "BUCKET_NAME",
                            "value": BUCKET_NAME
                        },
                        {
                            "name": "INPUT_KEY",
                            "value": input_key
                        },
                        {
                            "name": "AUDIO_KEY",
                            "value": audio_key
                        },
                        {
                            "name": "OUTPUT_KEY",
                            "value": output_key
                        }
                    ]
                }
            ]
        }
    )

    failures = response.get("failures", [])

    if failures:
        raise RuntimeError(
            f"ECS task failed to start: {json.dumps(failures)}"
        )

    tasks = response.get("tasks", [])

    if not tasks:
        raise RuntimeError("ECS returned no task after RunTask")

    task_arn = tasks[0]["taskArn"]

    logger.info("ECS task started: %s", task_arn)

    return {
        "task_arn": task_arn,
        "output_key": output_key
    }


# --------------------------------------------------
# Main Lambda Handler
# --------------------------------------------------

def lambda_handler(event, context):

    logger.info(
        "Received EventBridge event: %s",
        json.dumps(event)
    )

    detail = event.get("detail", {})

    job_name = detail.get("TranscriptionJobName")
    job_status = detail.get("TranscriptionJobStatus")

    if not job_name:
        raise ValueError("Missing TranscriptionJobName in event")

    if job_status != "COMPLETED":

        logger.warning(
            "Transcription job %s has status %s. Skipping.",
            job_name,
            job_status
        )

        return {
            "status": "SKIPPED",
            "job_name": job_name
        }

    # Retrieve existing job metadata.
    metadata_key = f"transcripts/metadata/{job_name}.json"

    metadata = load_json_from_s3(metadata_key)

    # --------------------------------------------------
    # Validate Detected Source Language
    # --------------------------------------------------

    language_result = validate_source_language(job_name)

    detected_language = language_result["language_code"]
    confidence = language_result["confidence"]

    metadata["detected_language"] = detected_language
    metadata["language_identification_score"] = confidence

    if not language_result["is_english"]:

        rejection_reason = (
            f"Unsupported source language: {detected_language}. "
            "Only English videos are accepted."
        )

        metadata["status"] = "LANGUAGE_REJECTED"
        metadata["rejection_reason"] = rejection_reason

        save_json_to_s3(metadata_key, metadata)

        logger.warning(
            "Job %s rejected: %s",
            job_name,
            rejection_reason
        )

        return {
            "status": "LANGUAGE_REJECTED",
            "job_name": job_name,
            "detected_language": detected_language,
            "confidence": confidence,
            "reason": rejection_reason
        }

    metadata["status"] = "LANGUAGE_VALIDATED"

    save_json_to_s3(metadata_key, metadata)

    logger.info(
        "English language validation passed: %s",
        detected_language
    )

    # --------------------------------------------------
    # Retrieve Original Transcript
    # --------------------------------------------------

    transcript_key = metadata["transcript_key"]

    transcript_data = load_json_from_s3(transcript_key)

    transcript_text = (
        transcript_data["results"]["transcripts"][0]["transcript"]
    )

    input_key = metadata["input_key"]

    logger.info(
        "Retrieved transcript: %s characters",
        len(transcript_text)
    )

    # --------------------------------------------------
    # Translate English Transcript Into Japanese
    # --------------------------------------------------

    logger.info(
        "Translating English transcript into %s",
        TARGET_LANGUAGE
    )

    translated_text = translate_text(transcript_text)

    translated_key = f"translated/{job_name}.json"

    translation_data = {
        "job_name": job_name,
        "source_language": detected_language,
        "target_language": TARGET_LANGUAGE,
        "input_key": input_key,
        "transcript_key": transcript_key,
        "original_text": transcript_text,
        "translated_text": translated_text
    }

    save_json_to_s3(translated_key, translation_data)

    logger.info(
        "Translation saved to s3://%s/%s",
        BUCKET_NAME,
        translated_key
    )

    # --------------------------------------------------
    # Generate Japanese Audio
    # --------------------------------------------------

    audio_key = synthesize_speech(
        translated_text,
        job_name
    )

    # --------------------------------------------------
    # Start ECS Video Processing
    # --------------------------------------------------

    ecs_result = start_ffmpeg_task(
        job_name=job_name,
        input_key=input_key,
        audio_key=audio_key
    )

    # --------------------------------------------------
    # Update Job Metadata
    # --------------------------------------------------

    metadata["status"] = "DUBBING_STARTED"
    metadata["translated_key"] = translated_key
    metadata["audio_key"] = audio_key
    metadata["output_key"] = ecs_result["output_key"]
    metadata["ecs_task_arn"] = ecs_result["task_arn"]

    save_json_to_s3(metadata_key, metadata)

    return {
        "status": "TRANSLATION_AUDIO_AND_VIDEO_PROCESSING_STARTED",
        "job_name": job_name,
        "source_language": detected_language,
        "language_confidence": confidence,
        "target_language": TARGET_LANGUAGE,
        "translated_key": translated_key,
        "audio_key": audio_key,
        "ecs_task_arn": ecs_result["task_arn"],
        "output_key": ecs_result["output_key"],
        "translated_preview": translated_text[:300]
    }
