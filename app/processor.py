import logging
import os
import subprocess
import tempfile
from pathlib import PurePosixPath

import boto3
from botocore.exceptions import ClientError


# --------------------------------------------------
# Logging
# --------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

logger = logging.getLogger(__name__)


# --------------------------------------------------
# Configuration
# --------------------------------------------------

BUCKET_NAME = os.environ.get("BUCKET_NAME")
INPUT_KEY = os.environ.get("INPUT_KEY")
AUDIO_KEY = os.environ.get("AUDIO_KEY")
OUTPUT_KEY = os.environ.get("OUTPUT_KEY")

AWS_REGION = (
    os.environ.get("AWS_REGION")
    or os.environ.get("AWS_DEFAULT_REGION")
    or "ap-southeast-1"
)

s3 = boto3.client("s3", region_name=AWS_REGION)


# --------------------------------------------------
# Input validation
# --------------------------------------------------

def validate_configuration():
    required = {
        "BUCKET_NAME": BUCKET_NAME,
        "INPUT_KEY": INPUT_KEY,
        "AUDIO_KEY": AUDIO_KEY,
        "OUTPUT_KEY": OUTPUT_KEY,
    }

    missing = [
        name for name, value in required.items()
        if not value
    ]

    if missing:
        raise ValueError(
            f"Missing environment variables: {', '.join(missing)}"
        )

    if not INPUT_KEY.startswith("raw/"):
        raise ValueError("INPUT_KEY must be inside raw/")

    if not AUDIO_KEY.startswith("audio/"):
        raise ValueError("AUDIO_KEY must be inside audio/")

    if not OUTPUT_KEY.startswith("finished/"):
        raise ValueError("OUTPUT_KEY must be inside finished/")

    if PurePosixPath(INPUT_KEY).name == "":
        raise ValueError("Invalid input video key")

    if PurePosixPath(AUDIO_KEY).name == "":
        raise ValueError("Invalid audio key")

    if not OUTPUT_KEY.lower().endswith(".mp4"):
        raise ValueError("OUTPUT_KEY must end with .mp4")


# --------------------------------------------------
# Download files from S3
# --------------------------------------------------

def download_from_s3(bucket, key, destination):

    logger.info("Downloading s3://%s/%s", bucket, key)

    try:
        s3.download_file(bucket, key, destination)
    except ClientError:
        logger.exception("S3 download failed: %s", key)
        raise

    if not os.path.isfile(destination):
        raise RuntimeError(f"Downloaded file not found: {destination}")

    if os.path.getsize(destination) == 0:
        raise RuntimeError(f"Downloaded file is empty: {key}")


# --------------------------------------------------
# Combine video and translated audio using FFmpeg
# --------------------------------------------------

def create_dubbed_video(video_path, audio_path, output_path):

    command = [
        "ffmpeg",
        "-y",
        "-i", video_path,
        "-i", audio_path,
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-af", "apad",
        "-shortest",
        "-movflags", "+faststart",
        output_path,
    ]

    logger.info("Starting FFmpeg video processing")

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=3600,
        check=False
    )

    if result.returncode != 0:
        logger.error("FFmpeg stderr: %s", result.stderr[-4000:])
        raise RuntimeError("FFmpeg video processing failed")

    if not os.path.isfile(output_path):
        raise RuntimeError("FFmpeg did not produce an output file")

    if os.path.getsize(output_path) == 0:
        raise RuntimeError("FFmpeg produced an empty output file")

    logger.info(
        "Dubbed video created successfully. Size: %s bytes",
        os.path.getsize(output_path)
    )


# --------------------------------------------------
# Upload completed video to S3
# --------------------------------------------------

def upload_to_s3(bucket, key, filename):

    logger.info("Uploading finished video to s3://%s/%s", bucket, key)

    try:
        s3.upload_file(
            filename,
            bucket,
            key,
            ExtraArgs={"ContentType": "video/mp4"}
        )
    except ClientError:
        logger.exception("S3 upload failed")
        raise

    logger.info("Upload completed successfully")


# --------------------------------------------------
# Main execution
# --------------------------------------------------

def main():

    logger.info("Starting AI video dubbing processor")

    validate_configuration()

    with tempfile.TemporaryDirectory() as temp_dir:

        video_path = os.path.join(temp_dir, "original.mp4")
        audio_path = os.path.join(temp_dir, "translated.mp3")
        output_path = os.path.join(temp_dir, "dubbed.mp4")

        download_from_s3(
            BUCKET_NAME,
            INPUT_KEY,
            video_path
        )

        download_from_s3(
            BUCKET_NAME,
            AUDIO_KEY,
            audio_path
        )

        create_dubbed_video(
            video_path,
            audio_path,
            output_path
        )

        upload_to_s3(
            BUCKET_NAME,
            OUTPUT_KEY,
            output_path
        )

    logger.info("AI video dubbing processor completed successfully")


if __name__ == "__main__":
    main()
