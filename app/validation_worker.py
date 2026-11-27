import json
import logging
import os
import subprocess
import tempfile
from datetime import datetime, timezone

import boto3

logger = logging.getLogger()
logging.basicConfig(level=logging.INFO)

BUCKET_NAME = os.environ["BUCKET_NAME"]
TABLE_NAME = os.environ["TABLE_NAME"]
REGION = os.environ.get("AWS_REGION", "ap-southeast-1")

s3 = boto3.client("s3", region_name=REGION)
dynamodb = boto3.resource("dynamodb", region_name=REGION)
table = dynamodb.Table(TABLE_NAME)


def update_job(job_id, status, **extra):
    item = {
        "job_id": job_id,
        "status": status,
        "updated_at": datetime.now(timezone.utc).isoformat()
    }

    item.update(extra)

    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression="SET " + ", ".join(
            f"#{key} = :{key}" for key in item if key != "job_id"
        ),
        ExpressionAttributeNames={
            f"#{key}": key for key in item if key != "job_id"
        },
        ExpressionAttributeValues={
            f":{key}": value for key, value in item.items()
            if key != "job_id"
        }
    )


def acquire_job(job_id):
    try:
        table.update_item(
            Key={"job_id": job_id},
            UpdateExpression="SET #status = :validating, updated_at = :updated_at",
            ConditionExpression="#status = :uploading",
            ExpressionAttributeNames={
                "#status": "status"
            },
            ExpressionAttributeValues={
                ":uploading": "UPLOADING",
                ":validating": "VALIDATING",
                ":updated_at": datetime.now(timezone.utc).isoformat()
            }
        )

        logger.info("Successfully acquired job: %s", job_id)
        return True

    except Exception as error:
        from botocore.exceptions import ClientError

        if (
            isinstance(error, ClientError)
            and error.response["Error"]["Code"] == "ConditionalCheckFailedException"
        ):
            logger.warning(
                "Job %s is already being processed or is no longer eligible.",
                job_id
            )
            return False

        raise

def validate_video(video_path):
    result = subprocess.run(
        ["python", "/app/validate_video.py", video_path],
        capture_output=True,
        text=True,
        timeout=180,
        check=False
    )

    try:
        validation = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(
            f"Validator returned invalid output: {result.stderr}"
        )

    if result.returncode != 0 or not validation.get("valid"):
        raise ValueError(
            validation.get("reason", "Video validation failed.")
        )

    return validation


def process_job(job_id, input_key):
    if not input_key.startswith("incoming/"):
        raise ValueError("Input file must be inside incoming/.")

    if not input_key.lower().endswith(".mp4"):
        raise ValueError("Only MP4 files are accepted.")

    if not acquire_job(job_id):
        return {
            "job_id": job_id,
            "status": "SKIPPED",
            "reason": "Job is already being processed or is no longer eligible."
        }

    with tempfile.TemporaryDirectory() as temp_dir:
        filename = os.path.basename(input_key)
        local_path = os.path.join(temp_dir, filename)

        logger.info("Downloading s3://%s/%s", BUCKET_NAME, input_key)

        s3.download_file(
            BUCKET_NAME,
            input_key,
            local_path
        )

        validation = validate_video(local_path)

        raw_key = f"raw/{job_id}.mp4"

        update_job(
            job_id,
            "VALIDATED",
            validation_format=validation["format"],
            has_video=True,
            has_audio=True
        )

        logger.info("Copying validated video to %s", raw_key)

        s3.copy_object(
            Bucket=BUCKET_NAME,
            Key=raw_key,
            CopySource={
                "Bucket": BUCKET_NAME,
                "Key": input_key
            },
            ContentType="video/mp4"
        )

        update_job(
            job_id,
            "TRANSCRIBING",
            raw_key=raw_key
        )

        return {
            "job_id": job_id,
            "status": "TRANSCRIBING",
            "raw_key": raw_key,
            "validation": validation
        }


def main():
    job_id = os.environ["JOB_ID"]
    input_key = os.environ["INPUT_KEY"]

    try:
        result = process_job(job_id, input_key)
        logger.info("Validation completed: %s", result)

    except ValueError as error:
        logger.warning("Video rejected: %s", error)

        update_job(
            job_id,
            "REJECTED",
            rejection_reason=str(error)
        )

        logger.info("Job %s rejected. No further processing.", job_id)
        return

    except Exception as error:
        logger.exception("Validation worker failed")

        try:
            update_job(
                job_id,
                "FAILED",
                failure_reason=str(error)
            )
        except Exception:
            logger.exception("Unable to update failed job status")

        raise


if __name__ == "__main__":
    main()
