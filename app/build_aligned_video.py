import os
import subprocess
from pathlib import Path

PROJECT_DIR = Path.cwd()
AUDIO_DIR = PROJECT_DIR / "audio_segments"

DOCKER_IMAGE = os.getenv(
    "FFMPEG_DOCKER_IMAGE",
    "aws-ai-video-dubbing-ffmpeg:v2"
)

SOURCE_VIDEO = PROJECT_DIR / "original-source.mp4"
OUTPUT_VIDEO = PROJECT_DIR / "japanese-dubbed-aligned.mp4"

VIDEO_DURATION = "35.908209"

# Original Amazon Transcribe dialogue start times.
SEGMENTS = [
    (1, 0.94, 1.00),
    (2, 4.13, 1.02),
    (3, 8.18, 1.00),
    (4, 9.02, 1.00),
    (5, 12.24, 1.00),
    (6, 15.74, 1.00),
    (7, 17.79, 1.03),
    (8, 21.21, 1.00),
    (9, 25.44, 1.00),
    (10, 28.16, 1.05),
    (11, 30.64, 1.00),
    (12, 33.34, 1.05),
]


def main():
    if not SOURCE_VIDEO.exists():
        raise FileNotFoundError(SOURCE_VIDEO)

    filter_parts = []
    command = [
        "docker", "run", "--rm",
        "-v", f"{PROJECT_DIR}:/project",
        "--entrypoint", "ffmpeg",
        DOCKER_IMAGE,
        "-y",
        "-i", "/project/original-source.mp4",
    ]

    for segment_id, start_time, speed in SEGMENTS:
        audio_file = AUDIO_DIR / f"segment_{segment_id:02d}.mp3"

        if not audio_file.exists():
            raise FileNotFoundError(audio_file)

        command.extend(["-i", f"/project/audio_segments/{audio_file.name}"])

        input_index = segment_id
        delay_ms = round(start_time * 1000)

        filters = f"[{input_index}:a]asetpts=PTS-STARTPTS"

        if speed != 1.0:
            filters += f",atempo={speed}"

        filters += f",adelay={delay_ms}:all=1[a{segment_id}]"
        filter_parts.append(filters)

    mix_inputs = "".join(
        f"[a{segment_id}]" for segment_id, _, _ in SEGMENTS
    )

    filter_parts.append(
        f"{mix_inputs}amix=inputs=12:duration=longest:"
        f"normalize=0,apad=whole_dur={VIDEO_DURATION}[aout]"
    )

    filter_graph = ";".join(filter_parts)

    command.extend([
        "-filter_complex", filter_graph,
        "-map", "0:v:0",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-t", VIDEO_DURATION,
        "-movflags", "+faststart",
        "/project/japanese-dubbed-aligned.mp4",
    ])

    print("Building timestamp-aligned dubbed video...")
    subprocess.run(command, check=True)

    print(f"\nCompleted: {OUTPUT_VIDEO}")


if __name__ == "__main__":
    main()
