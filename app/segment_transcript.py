
import json
from pathlib import Path

INPUT_FILE = Path("transcript-timing-test.json")
OUTPUT_FILE = Path("segments-test.json")

ABBREVIATIONS = {"Mr", "Mrs", "Ms", "Dr", "Prof"}

# Split when the pause between consecutive words exceeds this value.
SILENCE_GAP_SECONDS = 0.8


def segment_transcript(transcript):
    items = transcript["results"]["items"]

    segments = []
    words = []
    current_start = None
    current_end = None
    previous_end = None

    def save_segment():
        nonlocal words, current_start, current_end

        if not words:
            return

        segments.append({
            "segment_id": len(segments) + 1,
            "start_time": current_start,
            "end_time": current_end,
            "original_text": " ".join(words)
        })

        words = []
        current_start = None
        current_end = None

    for item in items:
        item_type = item.get("type")

        if item_type == "pronunciation":
            word = item["alternatives"][0]["content"]
            word_start = float(item["start_time"])
            word_end = float(item["end_time"])

            # Detect a long pause before the next word.
            if (
                words
                and previous_end is not None
                and word_start - previous_end > SILENCE_GAP_SECONDS
                and words[-1] not in ABBREVIATIONS
            ):
                save_segment()

            if current_start is None:
                current_start = word_start

            current_end = word_end
            words.append(word)
            previous_end = word_end

        elif item_type == "punctuation" and words:
            punctuation = item["alternatives"][0]["content"]

            if punctuation == "." and words[-1] in ABBREVIATIONS:
                words[-1] += "."
                continue

            words[-1] += punctuation

            if punctuation in {".", "?", "!"}:
                save_segment()

    save_segment()

    return segments


def main():
    with INPUT_FILE.open("r", encoding="utf-8") as file:
        transcript = json.load(file)

    segments = segment_transcript(transcript)

    with OUTPUT_FILE.open("w", encoding="utf-8") as file:
        json.dump(
            {"segments": segments},
            file,
            ensure_ascii=False,
            indent=2
        )

    print(f"Created {len(segments)} dialogue segments.")
    print(f"Output: {OUTPUT_FILE}")

    for segment in segments:
        print(
            f"{segment['segment_id']:02d} | "
            f"{segment['start_time']:.2f}s - "
            f"{segment['end_time']:.2f}s | "
            f"{segment['original_text']}"
        )


if __name__ == "__main__":
    main()
