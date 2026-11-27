import json
import logging
import re
from pathlib import Path

import boto3

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

REGION = "ap-southeast-1"
VOICE_ID = "Kazuha"
LANGUAGE_CODE = "ja-JP"
ENGINE = "neural"

INPUT_FILE = Path("translated-segments-test.json")
OUTPUT_DIR = Path("audio_segments")


polly = boto3.client("polly", region_name=REGION)


def generate_audio(segment):
    segment_id = segment["segment_id"]
    text = segment["translated_text"].strip()

    # Ensure dialogue has appropriate ending punctuation.
    if text and text[-1] not in "。！？!?":
        text += "。"

    response = polly.synthesize_speech(
        Text=text,
        OutputFormat="mp3",
        VoiceId=VOICE_ID,
        Engine=ENGINE,
        LanguageCode=LANGUAGE_CODE
    )

    output_file = OUTPUT_DIR / f"segment_{segment_id:02d}.mp3"

    with output_file.open("wb") as file:
        file.write(response["AudioStream"].read())

    logger.info("Generated: %s (%s bytes)",
                output_file, output_file.stat().st_size)

    return {
        "segment_id": segment_id,
        "start_time": segment["start_time"],
        "end_time": segment["end_time"],
        "original_text": segment["original_text"],
        "translated_text": text,
        "audio_file": str(output_file)
    }


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with INPUT_FILE.open("r", encoding="utf-8-sig") as file:
        data = json.load(file)

    audio_manifest = []

    for segment in data["segments"]:
        logger.info("Generating audio for segment %s",
                    segment["segment_id"])

        audio_manifest.append(generate_audio(segment))

    manifest_file = OUTPUT_DIR / "audio_manifest.json"

    with manifest_file.open("w", encoding="utf-8") as file:
        json.dump(
            {"segments": audio_manifest},
            file,
            ensure_ascii=False,
            indent=2
        )

    logger.info("Audio generation completed.")
    logger.info("Total clips: %s", len(audio_manifest))
    logger.info("Output directory: %s", OUTPUT_DIR)


if __name__ == "__main__":
    main()
