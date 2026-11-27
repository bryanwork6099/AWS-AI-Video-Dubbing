import json
import logging
import os
from pathlib import Path

import boto3

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

REGION = os.environ.get("AWS_REGION", "ap-southeast-1")
MODEL_ID = "global.anthropic.claude-sonnet-5-5"
TARGET_LANGUAGE = "Japanese"

INPUT_FILE = Path("segments-test.json")
OUTPUT_FILE = Path("translated-segments-test.json")

bedrock = boto3.client("bedrock-runtime", region_name=REGION)


def translate_segment(text):
    prompt = f"""
Translate the following English dialogue into natural,
conversational {TARGET_LANGUAGE} suitable for spoken video dubbing.

Requirements:
- Preserve the original meaning and conversational tone.
- Use natural spoken Japanese.
- Keep the translation concise where possible.
- Preserve names and product names.
- Return only the translated sentence.
- Do not include explanations or quotation marks.

English:
{text}
"""

    response = bedrock.converse(
        modelId=MODEL_ID,
        messages=[
            {
                "role": "user",
                "content": [{"text": prompt}]
            }
        ],
        inferenceConfig={
            "maxTokens": 500
        }
    )

    return response["output"]["message"]["content"][0]["text"].strip()


def main():
    with INPUT_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    segments = data["segments"]

    for segment in segments:
        logger.info(
            "Translating segment %s: %s",
            segment["segment_id"],
            segment["original_text"]
        )

        translated_text = translate_segment(
            segment["original_text"]
        )

        segment["translated_text"] = translated_text

        logger.info("Japanese: %s", translated_text)

    with OUTPUT_FILE.open("w", encoding="utf-8") as file:
        json.dump(
            {"segments": segments},
            file,
            ensure_ascii=False,
            indent=2
        )

    logger.info("Translation completed: %s", OUTPUT_FILE)
    logger.info("Total translated segments: %s", len(segments))


if __name__ == "__main__":
    main()
