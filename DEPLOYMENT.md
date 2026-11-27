# AWS AI Video Dubbing — Deployment Guide

## 1. Purpose and deployment model

This guide describes the deployment considerations and sequence for the AWS AI Video Dubbing project.

The repository contains application code and selected configuration examples. It is **not currently a one-command infrastructure deployment package**. Some AWS resources, event integrations, API Gateway settings, IAM roles, networking, and environment-specific values must be configured in the AWS account.

Use this guide alongside the actual deployed Lambda code, ECS task definitions, Dockerfiles, frontend configuration, and AWS console settings. Do not assume that example names or values in this guide match every AWS account.

## 2. Architecture deployed

The application uses:

- React and Vite for the frontend.
- Amazon API Gateway and AWS Lambda for the HTTP API.
- Amazon S3 for uploads and processing artifacts.
- Amazon DynamoDB for job records and status.
- Amazon ECS with AWS Fargate for video validation and FFmpeg processing.
- Amazon ECR for container images.
- Amazon Transcribe for speech-to-text and language identification.
- Amazon EventBridge for transcription-completion event delivery.
- Amazon Bedrock for English-to-Japanese translation.
- Amazon Polly for Japanese speech synthesis.
- AWS IAM for permissions.
- Amazon CloudWatch Logs for diagnostics.

## 3. Prerequisites

Before deploying, prepare:

### Local tools
- An AWS account with permission to create and configure the required services.
- AWS CLI installed and configured for the intended account and Region.
- Docker Desktop or another supported Docker environment.
- Node.js and npm for the React/Vite frontend.
- Python for local validation and Python dependencies.
- Git for source control.

Verify the tools:

```powershell
aws --version
docker --version
node --version
npm --version
python --version
git --version
```

Verify the AWS identity and Region:

```powershell
aws sts get-caller-identity
aws configure get region
```

Use the intended AWS account and Region consistently. The examples below use placeholders; do not copy placeholder values literally.

### AWS service access
Confirm that the selected Region supports the AWS services and model/voice options required by the application. Check Amazon Bedrock model access and the availability of the required Transcribe and Polly capabilities in that Region.

### Cost awareness
The workflow may incur charges for:
- S3 storage and requests.
- API Gateway requests.
- Lambda invocations and duration.
- DynamoDB reads and writes.
- Transcribe jobs.
- Bedrock model inference.
- Polly synthesis.
- ECS Fargate task runtime.
- ECR image storage.
- CloudWatch Logs.
- Data transfer.

Review current AWS pricing and configure budgets or alerts before running repeated tests.

## 4. Review the repository before deployment

From the repository root:

```powershell
git status
Get-ChildItem -Force
```

Review these areas:

| Path | What to inspect |
|---|---|
| `frontend/` | Frontend API calls, environment variables, and build configuration |
| `web-api-update/` | API Lambda routes, request handling, and environment variables |
| `processing-lambda-deployed/` | Transcription completion handling, Bedrock, Polly, and ECS orchestration |
| `app/` | Validation, translation, audio generation, and FFmpeg processing logic |
| `docker/` | Container build instructions |
| `validator-task-definition.json` | Validator task CPU, memory, image, roles, and networking configuration |
| `*-policy.json` | Example IAM permissions |
| `api-cors.json` and `s3-cors.json` | CORS configuration examples |
| `requirements.txt` | Python dependencies |

Do not deploy policy examples without reviewing and narrowing their resource ARNs and actions for the target environment.

## 5. Deployment sequence

The following order reflects the application's dependencies. Some resources may already exist in your AWS account; verify them before creating duplicates.

### Step 1 — Prepare the S3 bucket

Create or identify the S3 bucket used by the application.

Configure:
- The bucket in the intended AWS Region.
- Block Public Access unless a specific reviewed design requires otherwise.
- Encryption and appropriate access logging.
- CORS rules that permit the intended frontend origin and required upload method/headers.
- Lifecycle rules for temporary uploads and intermediate artifacts where appropriate.

The application uses logical prefixes for different processing stages, including `raw/`, `translated/`, `audio/`, and `finished/`. Confirm the exact prefixes and object keys used by the current code.

### Step 2 — Prepare the DynamoDB job table

Create or identify the DynamoDB table expected by the web API and processing code.

Confirm:
- The table name matches the Lambda environment configuration.
- The partition key name and data type match the code.
- Any additional indexes or attributes required by the implementation are configured.
- The Lambda execution role has only the necessary read/write permissions.

Do not assume a table schema from its name alone. Check the actual key structure used by the deployed handler.

### Step 3 — Configure IAM roles and policies

Prepare the execution roles and permissions required by the components.

At minimum, review permissions for:

**Web API Lambda**
- Creating and reading job records.
- Creating presigned S3 upload URLs.
- Checking uploaded objects.
- Starting the validator ECS task.
- Passing only the required ECS task role, if `iam:PassRole` is needed.

**Validator ECS task**
- Reading the uploaded object.
- Copying accepted input to the expected S3 prefix.
- Updating the job record if the validator performs that operation.
- Writing logs to CloudWatch.

**Processing Lambda**
- Reading transcription output.
- Calling Bedrock and Polly.
- Reading/writing the required S3 objects.
- Updating DynamoDB job status.
- Starting the FFmpeg ECS task.
- Passing the required ECS task role, if needed.

**FFmpeg ECS task**
- Reading the source video and generated audio.
- Writing the finished video to S3.
- Writing logs to CloudWatch.

**EventBridge**
- Permission to invoke the processing Lambda through the configured target permission.

Use the repository's policy JSON files as starting examples only. Replace placeholder ARNs and scope every permission to the specific resources and actions required.

### Step 4 — Build and publish container images

The project uses container images for validation and FFmpeg processing. Create or identify the required ECR repositories and build the images using the Dockerfiles under `docker/`.

First inspect the Dockerfiles and task definitions to confirm which image belongs to which ECS task.

A typical ECR authentication command is:

```powershell
aws ecr get-login-password --region YOUR_AWS_REGION | docker login --username AWS --password-stdin YOUR_ACCOUNT_ID.dkr.ecr.YOUR_AWS_REGION.amazonaws.com
```

After creating the appropriate ECR repository, tag and push the relevant image. Example pattern:

```powershell
docker build -f .\docker\Dockerfile.validator -t YOUR_VALIDATOR_IMAGE:latest .
docker tag YOUR_VALIDATOR_IMAGE:latest YOUR_ACCOUNT_ID.dkr.ecr.YOUR_AWS_REGION.amazonaws.com/YOUR_ECR_REPOSITORY:latest
docker push YOUR_ACCOUNT_ID.dkr.ecr.YOUR_AWS_REGION.amazonaws.com/YOUR_ECR_REPOSITORY:latest
```

The image name, Dockerfile, build context, architecture, and repository must match the actual task definition. Repeat the process for the FFmpeg processing image using its corresponding Dockerfile.

Do not assume that the validator Dockerfile is also the processing Dockerfile. Inspect the repository before building.

### Step 5 — Configure ECS and Fargate

Create or update the ECS cluster, task definitions, networking, and logging configuration.

For each task definition, verify:
- Container image URI points to the correct ECR image.
- CPU and memory satisfy the workload.
- Task execution role can pull the image and write logs.
- Task role has the required S3/DynamoDB permissions.
- Subnets have the required network connectivity.
- Security groups allow required outbound connectivity.
- CloudWatch log group and stream configuration are correct.
- Environment variables and command overrides match the container code.

The validator and FFmpeg worker may have different CPU, memory, IAM, and network requirements.

### Step 6 — Deploy the Lambda functions

Deploy the web API Lambda and processing Lambda using the packaging/runtime settings required by their code.

For each function, verify:
- Runtime and architecture.
- Handler name.
- Deployment package or image configuration.
- Execution role.
- Timeout and memory.
- Environment variables.
- VPC configuration, if used.
- CloudWatch logging permissions.

Check the actual handler names in the source files. The web API and processing Lambda are separate components and may require different dependencies and permissions.

### Step 7 — Configure Amazon Transcribe and EventBridge

Configure the AWS-side orchestration that starts transcription after successful validation.

Then configure an EventBridge rule for the relevant Transcribe job completion event and set the processing Lambda as its target.

Verify:
- The event pattern matches the intended transcription job completion events.
- The target Lambda has permission for EventBridge invocation.
- The processing Lambda can identify the job and retrieve its transcript.
- Duplicate or repeated events are handled safely by the processing logic.

This event configuration is an AWS account resource and is not fully provisioned by the repository.

### Step 8 — Configure Amazon Bedrock and Polly

For Amazon Bedrock:
- Confirm that the required model is available in the selected Region.
- Complete any model access or enablement steps required by the account.
- Set the model identifier expected by the processing code.
- Grant the processing Lambda only the required model invocation permission.

For Amazon Polly:
- Confirm that the selected Japanese voice is available.
- Set the voice and language configuration expected by the code.
- Grant the processing Lambda the required synthesis permission.

Validate the model ID, voice ID, language settings, and request formats against the deployed code.

### Step 9 — Configure API Gateway

Configure API Gateway routes and integrations to match the web API Lambda implementation.

Review:
- HTTP methods and route paths.
- Lambda integrations and invocation permissions.
- Deployment stage and endpoint URL.
- CORS behavior for the frontend origin.
- Authorization and throttling requirements.

Do not infer API route paths from this guide. Use the actual route handling in the Lambda and the corresponding frontend API calls.

### Step 10 — Configure the frontend

In `frontend/`, create or update `.env.local` using the API base URL for the deployed API.

Example:

```dotenv
VITE_API_BASE_URL=https://YOUR_API_ID.execute-api.YOUR_AWS_REGION.amazonaws.com
```

Use the exact endpoint and stage configured in API Gateway. Check whether the frontend code appends route paths or stage names itself; avoid duplicating a stage path.

Install dependencies and run locally:

```powershell
cd .\frontend
npm install
npm run dev
```

For a production build:

```powershell
npm run build
```

The generated build output can be hosted using a suitable static web hosting service, such as an S3 website origin behind a CDN, or another static hosting platform. Configure the frontend environment variable for the production API endpoint before building. Review routing, HTTPS, caching, and API CORS settings for the selected hosting design.

## 6. Post-deployment verification

Test the complete workflow using a short, non-sensitive MP4 containing clear English speech.

### Frontend and API
- Frontend loads successfully.
- Browser developer tools show the expected API hostname.
- Job creation returns a job identifier.
- The API returns a usable presigned S3 upload URL.

### S3 upload
- Browser upload succeeds.
- The object appears in the expected upload location.
- The API receives the upload-completion notification.

### Validation
- ECS starts the validator task.
- The task exits successfully for a valid MP4.
- Accepted input is copied to the expected `raw/` prefix.
- Invalid input is rejected with a useful status/error.

### Transcription and translation
- The Transcribe job starts and completes.
- EventBridge delivers the completion event.
- The processing Lambda is invoked.
- The transcript is available.
- Bedrock produces Japanese translated text.

### Speech and video processing
- Polly generates Japanese audio.
- The audio artifact is stored in S3.
- The FFmpeg ECS task starts and exits successfully.
- The finished MP4 is stored in the expected output prefix.

### Result
- The frontend reports completion.
- The Japanese-dubbed video plays.
- The translated text is displayed correctly.
- The download action works.

Use CloudWatch Logs, ECS task stopped reasons, API Gateway logs, and DynamoDB job records to investigate failures.

## 7. Troubleshooting guide

| Symptom | Areas to investigate |
|---|---|
| Frontend calls `undefined/jobs` or `localhost/.../undefined/jobs` | Check the frontend environment variable name, `.env.local`, Vite environment loading, and restart the dev server after changing environment files |
| API returns 404 | Check the request URL, HTTP method, API Gateway route, deployment stage, and frontend route construction |
| S3 upload returns 403 | Check presigned URL expiration, bucket CORS, object key, content type, signer permissions, and bucket policy |
| S3 upload returns 404 | Check the bucket/endpoint in the presigned URL and whether the URL was generated for the intended bucket and Region |
| Validator task fails to start | Check ECS cluster, task definition, subnet, security group, task execution role, image URI, and `iam:PassRole` |
| Validator task starts but fails | Inspect the container logs, input object key, media validation output, and task role permissions |
| Transcribe job does not start | Check the validation-to-transcription trigger and the permissions/configuration of that AWS-side orchestration |
| Processing Lambda is not invoked | Check the Transcribe completion event, EventBridge rule state/pattern, target, and Lambda invocation permission |
| Bedrock call fails | Check model availability/access, model identifier, Region, request format, and Lambda IAM permissions |
| Polly call fails | Check voice/language compatibility, request parameters, Region, and IAM permissions |
| FFmpeg task fails | Inspect ECS stopped reason and container logs; check source/audio object keys, task role permissions, disk space, CPU, memory, and FFmpeg arguments |
| Job remains in processing state | Compare the DynamoDB job record with Lambda logs, EventBridge delivery, and ECS task status |
| Browser cannot call API | Check API endpoint, CORS configuration, HTTP method, allowed headers, and production frontend origin |

Do not change multiple AWS resources at once while troubleshooting. Identify the failing request or task first, then change and verify the specific component.

## 8. Security and production-readiness checklist

Before exposing the application publicly:

- [ ] Keep AWS credentials and secret environment files out of Git.
- [ ] Use IAM roles and least-privilege policies.
- [ ] Keep S3 Block Public Access enabled unless a reviewed architecture explicitly requires otherwise.
- [ ] Restrict presigned URL lifetime and permitted upload behavior.
- [ ] Validate uploaded media and enforce file size limits.
- [ ] Configure API authentication, throttling, and abuse protection as appropriate.
- [ ] Restrict CORS to the intended frontend origins.
- [ ] Encrypt data at rest and in transit.
- [ ] Configure log retention and avoid logging secrets or presigned URLs.
- [ ] Define lifecycle/retention policies for source and intermediate media.
- [ ] Set AWS Budgets or cost alerts.
- [ ] Test failure handling, retries, duplicate events, and cleanup.
- [ ] Review privacy requirements for video, audio, and transcript data.

## 9. Cleanup and cost control

When the project is not in use, review and remove resources that are no longer needed. Depending on the deployment, these may include:
- ECS services, clusters, and task definitions no longer required.
- ECR images and repositories.
- Lambda functions and unused versions.
- API Gateway APIs and stages.
- EventBridge rules and targets.
- DynamoDB tables.
- S3 objects and buckets.
- CloudWatch log groups.
- IAM roles and policies created only for this project.

**Important:** Check resource dependencies and back up any data you need before deleting resources. Empty S3 buckets before deleting them. Avoid deleting shared resources or resources used by other projects.

## 10. Deployment limitations

This guide is a deployment checklist and operational reference, not a tested, automated infrastructure installer. Resource names, environment variables, API paths, IAM permissions, task sizing, and AWS-side event configuration must be verified against the actual code and target AWS account.

For the system design and component responsibilities, see [EXPLANATION.md](EXPLANATION.md). For the project overview and screenshots, see [README.md](README.md).
