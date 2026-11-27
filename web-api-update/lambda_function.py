import json
import logging
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

BUCKET_NAME = os.environ["BUCKET_NAME"]
TABLE_NAME = os.environ["TABLE_NAME"]
REGION = os.environ.get("AWS_REGION", "ap-southeast-1")

ECS_CLUSTER = os.environ.get(
    "ECS_CLUSTER",
    "aws-ai-video-dubbing-cluster"
)

ECS_TASK_DEFINITION = os.environ["ECS_TASK_DEFINITION"]

ECS_SUBNETS = os.environ["ECS_SUBNETS"].split(",")

ECS_SECURITY_GROUP = os.environ["ECS_SECURITY_GROUP"]

s3 = boto3.client("s3", region_name=REGION)
dynamodb = boto3.resource("dynamodb", region_name=REGION)
ecs = boto3.client("ecs", region_name=REGION)

table = dynamodb.Table(TABLE_NAME)

def json_serializer(value):
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)

    raise TypeError(
        f"Object of type {type(value).__name__} is not JSON serializable"
    )


def response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*"
        },
        "body": json.dumps(
            body,
            ensure_ascii=False,
            default=json_serializer
        )
    }

def parse_body(event):
    body = event.get("body")

    if isinstance(body, str):
        return json.loads(body)

    if isinstance(body, dict):
        return body

    return {}


def create_upload_job(event):
    body = parse_body(event)

    filename = body.get("filename", "").strip()

    if not filename:
        return response(400, {
            "error": "Filename is required."
        })

    if not filename.lower().endswith(".mp4"):
        return response(400, {
            "error": "Only MP4 files are accepted."
        })

    job_id = str(uuid.uuid4())
    input_key = f"incoming/{job_id}.mp4"

    upload_url = s3.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": BUCKET_NAME,
            "Key": input_key,
            "ContentType": "video/mp4"
        },
        ExpiresIn=900
    )

    created_at = datetime.now(timezone.utc).isoformat()

    table.put_item(
        Item={
            "job_id": job_id,
            "status": "UPLOADING",
            "source_language": "English",
            "target_language": "Japanese",
            "original_filename": filename,
            "input_key": input_key,
            "created_at": created_at
        },
        ConditionExpression="attribute_not_exists(job_id)"
    )

    logger.info("Created upload job: %s", job_id)

    return response(200, {
        "job_id": job_id,
        "status": "UPLOADING",
        "upload_url": upload_url,
        "upload_key": input_key,
        "expires_in": 900,
        "required_content_type": "video/mp4"
    })


def complete_upload(event):
    path_parameters = event.get("pathParameters") or {}
    job_id = path_parameters.get("jobId")

    if not job_id:
        return response(400, {
            "error": "Job ID is required."
        })

    # Retrieve the job from DynamoDB.
    result = table.get_item(
        Key={"job_id": job_id},
        ConsistentRead=True
    )

    job = result.get("Item")

    if not job:
        return response(404, {
            "error": "Job not found."
        })

    input_key = job.get("input_key")

    if not input_key or input_key != f"incoming/{job_id}.mp4":
        return response(400, {
            "error": "Invalid job input configuration."
        })

    # Only allow completion of jobs awaiting upload.
    if job.get("status") != "UPLOADING":
        existing_task = job.get("validator_task_arn")
        current_status = job.get("status")

        if existing_task or current_status in (
            "VALIDATING",
            "VALIDATED",
            "TRANSCRIBING",
            "LANGUAGE_VALIDATED",
            "TRANSLATING",
            "DUBBING",
            "DUBBING_STARTED",
            "COMPLETED"
        ):
            return response(202, {
                "job_id": job_id,
                "status": current_status,
                "validator_task_arn": existing_task,
                "message": "This job has already been submitted or is processing."
            })

        return response(409, {
            "error": "Job is not awaiting upload.",
            "status": current_status
        })

    # Confirm that the uploaded S3 object exists and is non-empty.
    try:
        head = s3.head_object(
            Bucket=BUCKET_NAME,
            Key=input_key
        )

    except ClientError as error:
        error_code = error.response.get(
            "Error", {}
        ).get("Code", "")

        if error_code in ("404", "NoSuchKey", "NotFound"):
            return response(409, {
                "error": "Uploaded video was not found."
            })

        raise

    if head.get("ContentLength", 0) <= 0:
        return response(400, {
            "error": "Uploaded video is empty."
        })

    # Launch the validator using a stable idempotency token.
    # The same job ID and request configuration are reused on retries.
    result = ecs.run_task(
        cluster=ECS_CLUSTER,
        taskDefinition=ECS_TASK_DEFINITION,
        launchType="FARGATE",
        count=1,
        platformVersion="LATEST",
        clientToken=job_id,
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
                    "name": "video-validator",
                    "environment": [
                        {
                            "name": "JOB_ID",
                            "value": job_id
                        },
                        {
                            "name": "INPUT_KEY",
                            "value": input_key
                        }
                    ]
                }
            ]
        }
    )

    failures = result.get("failures", [])
    tasks = result.get("tasks", [])

    if failures or not tasks:
        logger.error(
            "Validator launch failed for job %s: %s",
            job_id,
            failures
        )

        return response(502, {
            "error": "Unable to start video validation."
        })

    task_arn = tasks[0]["taskArn"]

    requested_at = datetime.now(timezone.utc).isoformat()

    # Do not change the job status here.
    # The validator worker changes UPLOADING to VALIDATING.
    # This update only records the ECS task information.
    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression=(
            "SET validator_task_arn = :task_arn, "
            "validator_requested_at = :requested_at"
        ),
        ConditionExpression="attribute_exists(job_id)",
        ExpressionAttributeValues={
            ":task_arn": task_arn,
            ":requested_at": requested_at
        }
    )

    logger.info(
        "Validator started for job %s: %s",
        job_id,
        task_arn
    )

    return response(202, {
        "job_id": job_id,
        "status": "VALIDATION_REQUESTED",
        "validator_task_arn": task_arn,
        "message": "Video uploaded. Validation has been started."
    })

def get_job_status(event):
    path_parameters = event.get("pathParameters") or {}
    job_id = path_parameters.get("jobId")

    if not job_id:
        return response(400, {
            "error": "Job ID is required."
        })

    result = table.get_item(
        Key={"job_id": job_id},
        ConsistentRead=True
    )

    job = result.get("Item")

    if not job:
        return response(404, {
            "error": "Job not found."
        })

    # Return safe job information.
    job_status = {
        "job_id": job_id,
        "status": job.get("status"),
        "source_language": job.get("source_language"),
        "target_language": job.get("target_language"),
        "original_filename": job.get("original_filename"),
        "created_at": job.get("created_at"),
        "updated_at": job.get("updated_at"),
        "completed_at": job.get("completed_at"),
        "output_size": job.get("output_size"),
        "rejection_reason": job.get("rejection_reason"),
        "failure_reason": job.get("failure_reason")
    }

    # Generate playback and download URLs only for completed jobs.
    if job.get("status") == "COMPLETED":
        output_key = job.get("output_key")

        if output_key and output_key.startswith("finished/"):
            try:
                s3.head_object(
                    Bucket=BUCKET_NAME,
                    Key=output_key
                )

                job_status["playback_url"] = (
                    s3.generate_presigned_url(
                        ClientMethod="get_object",
                        Params={
                            "Bucket": BUCKET_NAME,
                            "Key": output_key,
                            "ResponseContentType": "video/mp4",
                            "ResponseContentDisposition": (
                                f'inline; filename="japanese-dubbed-{job_id}.mp4"'
                            )
                        },
                        ExpiresIn=900
                    )
                )

                job_status["download_url"] = (
                    s3.generate_presigned_url(
                        ClientMethod="get_object",
                        Params={
                            "Bucket": BUCKET_NAME,
                            "Key": output_key,
                            "ResponseContentType": "video/mp4",
                            "ResponseContentDisposition": (
                                f'attachment; filename="japanese-dubbed-{job_id}.mp4"'
                            )
                        },
                        ExpiresIn=900
                    )
                )

                job_status["video_url_expires_in"] = 900
                # Retrieve the existing Japanese translation from S3.
                translation_key = (
                    "translated/"
                    + output_key.rsplit("/", 1)[-1].rsplit(".", 1)[0]
                    + ".json"
                )

                try:
                    translation_object = s3.get_object(
                        Bucket=BUCKET_NAME,
                        Key=translation_key
                    )

                    translation_data = json.loads(
                        translation_object["Body"].read().decode("utf-8")
                    )

                    job_status["translated_text"] = translation_data.get(
                        "translated_text", ""
                    )

                    job_status["translation_language"] = translation_data.get(
                        "target_language", "Japanese"
                    )

                except ClientError:
                    logger.exception(
                        "Unable to retrieve translation for job %s",
                        job_id
                    )

                    job_status["translated_text"] = ""

            except ClientError:
                logger.exception(
                    "Unable to generate video URLs for job %s",
                    job_id
                )

                return response(500, {
                    "error": "Unable to retrieve completed video."
                })

    return response(200, job_status)

def lambda_handler(event, context):
    try:
        route_key = event.get("routeKey", "")

        logger.info("Received API route: %s", route_key)

        if route_key == "POST /jobs":
            return create_upload_job(event)

        if route_key == "POST /jobs/{jobId}/complete":
            return complete_upload(event)

        if route_key == "GET /jobs/{jobId}":
            return get_job_status(event)

        return response(404, {
            "error": "Route not found."
        })

    except Exception:
        logger.exception("Web API request failed")

        return response(500, {
            "error": "Internal server error."
        })
