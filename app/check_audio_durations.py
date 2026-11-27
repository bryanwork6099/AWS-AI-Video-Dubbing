import json
import subprocess
from pathlib import Path

PROJECT_DIR = Path.cwd()
AUDIO_DIR = PROJECT_DIR / "audio_segments"
MANIFEST = AUDIO_DIR / "audio_manifest.json"

DOCKER_IMAGE = os.getenv(
    "FFMPEG_DOCKER_IMAGE",
    "aws-ai-video-dubbing-ffmpeg:v2"
)


def get_duration(audio_file):
    container_path = f"/audio_segments/{audio_file.name}"

    command = [
        "docker", "run", "--rm",
        "-v", f"{AUDIO_DIR.resolve()}:/audio_segments",
        "--entrypoint", "ffprobe",
        DOCKER_IMAGE,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        container_path
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=True
    )

    return float(result.stdout.strip())


def main():
    with MANIFEST.open("r", encoding="utf-8-sig") as file:
        data = json.load(file)

    print("\nAUDIO DURATION ANALYSIS\n")

    for segment in data["segments"]:
        start = float(segment["start_time"])
        end = float(segment["end_time"])

        available = end - start
        audio_file = AUDIO_DIR / Path(segment["audio_file"]).name

        duration = get_duration(audio_file)
        difference = duration - available

        print(
            f"Segment {segment['segment_id']:02d} | "
            f"Available: {available:.2f}s | "
            f"Audio: {duration:.2f}s | "
            f"Difference: {difference:+.2f}s"
        )


if __name__ == "__main__":
    main()
