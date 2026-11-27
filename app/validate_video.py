import json
import logging
import subprocess
import sys
import os

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def validate_video(video_path):

    if not os.path.isfile(video_path):
        raise ValueError("Uploaded video file does not exist.")

    if os.path.getsize(video_path) == 0:
        raise ValueError("Uploaded video file is empty.")

    if not video_path.lower().endswith(".mp4"):
        raise ValueError("Only MP4 files are accepted.")

    command = [
        "ffprobe",
        "-v", "error",
        "-show_entries",
        "format=format_name:stream=codec_type",
        "-of", "json",
        video_path
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=120,
        check=False
    )

    if result.returncode != 0:
        raise ValueError("Invalid or unreadable video file.")

    try:
        probe_data = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise ValueError("Unable to inspect video file.")

    format_name = probe_data.get("format", {}).get("format_name", "")

    streams = probe_data.get("streams", [])

    stream_types = [
        stream.get("codec_type")
        for stream in streams
    ]

    if "mp4" not in format_name.split(","):
        raise ValueError("File is not a valid MP4 container.")

    if "video" not in stream_types:
        raise ValueError("Video stream is missing.")

    if "audio" not in stream_types:
        raise ValueError("Audio stream is missing.")

    logger.info("Video validation successful.")

    return {
        "valid": True,
        "format": format_name,
        "has_video": True,
        "has_audio": True
    }


if __name__ == "__main__":

    if len(sys.argv) != 2:
        print("Usage: python validate_video.py <video_path>")
        sys.exit(1)

    try:
        result = validate_video(sys.argv[1])
        print(json.dumps(result, indent=2))

    except Exception as error:
        print(json.dumps({
            "valid": False,
            "reason": str(error)
        }, indent=2))

        sys.exit(1)
