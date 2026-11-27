# AWS AI Video Dubbing

An AWS-powered web application that transforms **English MP4 videos into Japanese-dubbed videos** using managed AI services and containerized media processing.

> **Project status:** Working portfolio project. The repository contains the React/Vite frontend, Python processing code, Lambda handlers, Dockerfiles, IAM policy examples, and ECS task-definition configuration. Some AWS-side orchestration and deployment settings are configured in the AWS environment and are not fully automated by this repository.

## Demo

**Application:** [Add your publicly accessible application URL here]

**Demo workflow:** Upload an English MP4 video, monitor the processing status, and watch or download the completed Japanese-dubbed video.

## Documentation

Additional documentation is available to help understand and deploy this project.

| Document | Description |
|---|---|
| [EXPLANATION.md](EXPLANATION.md) | Detailed explanation of the architecture, AWS services, application workflow, component responsibilities, and technical design decisions. |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Deployment prerequisites, AWS configuration, IAM permissions, ECS, Lambda, API Gateway, frontend deployment, verification, troubleshooting, and cleanup. |

## Application Screenshots

### 1. Upload Screen

Select and upload an English MP4 video through the web interface.

![AWS AI Video Dubbing - Upload Screen](docs/screenshots/01-upload-screen.png)

### 2. Processing Status

Monitor the video processing workflow while the AWS services perform transcription, translation, speech generation, and video assembly.

![AWS AI Video Dubbing - Processing Status](docs/screenshots/02-processing-status.png)

### 3. Completed Result

View the completed Japanese-dubbed video and access the translated content and download functionality.

![AWS AI Video Dubbing - Completed Result](docs/screenshots/03-completed-result.png)

## What it does

1. Accepts an English MP4 video through a browser interface.
2. Creates a processing job and a time-limited S3 presigned upload URL.
3. Uploads the video directly from the browser to Amazon S3.
4. Validates the uploaded video in an Amazon ECS Fargate task.
5. Uses Amazon Transcribe to transcribe the source audio and identify the source language.
6. Uses Amazon Bedrock to translate the English transcript into natural Japanese.
7. Uses Amazon Polly neural text-to-speech to generate Japanese audio.
8. Runs an FFmpeg container on Amazon ECS Fargate to combine the original video stream with the generated Japanese audio.
9. Stores the finished MP4 in Amazon S3 and exposes playback/download links through the application.

The current application flow is configured for **English-to-Japanese** dubbing and MP4 input.

## Architecture

![AWS AI Video Dubbing architecture](docs/architecture.svg)

The editable Mermaid source is available at [docs/architecture.mmd](docs/architecture.mmd).

### Processing flow

- **Frontend:** React and Vite provide the upload experience, job progress display, Japanese translation preview, video playback, and download action.
- **API:** Amazon API Gateway routes requests to the web API AWS Lambda function.
- **Upload and job tracking:** The API creates a job record in Amazon DynamoDB and returns a presigned Amazon S3 upload URL. The browser uploads the MP4 directly to S3.
- **Validation:** The API starts an ECS Fargate validator task. The validator checks the MP4, updates the job status, and copies accepted input into the `raw/` S3 prefix.
- **Transcription and translation:** Amazon Transcribe produces the transcript and language identification. An EventBridge transcription-completion event invokes the processing Lambda. The Lambda validates that the detected source language is English and calls Amazon Bedrock for Japanese translation.
- **Speech generation:** Amazon Polly generates Japanese neural speech. The generated audio and translation artifacts are stored in S3.
- **Video assembly:** The processing Lambda starts an ECS Fargate FFmpeg task. The container downloads the source MP4 and generated audio, combines the original video stream with the Japanese audio, and uploads the finished MP4 to S3.
- **Result retrieval:** The frontend polls the API for job status and displays the completed video, translated text, and download action when available.

> **Deployment note:** The repository includes the application handlers and worker code. The AWS-side trigger/configuration that starts transcription after validation, EventBridge rules, API Gateway integration, resource provisioning, and some environment-specific settings must be configured in the AWS account. Review your deployed AWS resources before treating this diagram as an infrastructure-as-code deployment blueprint.

## AWS services and technologies

| Service / technology | Purpose |
|---|---|
| Amazon S3 | Stores uploaded videos, validated source videos, transcripts/metadata, translated text, generated audio, and finished videos |
| Amazon API Gateway | Exposes the application API |
| AWS Lambda | Handles API requests and post-transcription processing orchestration |
| Amazon DynamoDB | Stores job metadata and processing status |
| Amazon ECS with AWS Fargate | Runs video validation and FFmpeg processing containers |
| Amazon ECR | Stores container images used by ECS tasks |
| Amazon Transcribe | Converts source speech to text and identifies the source language |
| Amazon Bedrock | Translates the English transcript into Japanese |
| Amazon Polly | Generates Japanese neural text-to-speech audio |
| Amazon EventBridge | Delivers the transcription-completion event to the processing Lambda |
| Amazon CloudWatch Logs | Captures Lambda and ECS task logs |
| IAM | Controls access between application components |
| React / Vite | Browser-based user interface |
| Python / Boto3 | AWS service integration and processing logic |
| Docker / FFmpeg | Containerized media validation and video/audio assembly |

## Repository structure

```text
.
├── app/
│   ├── build_aligned_video.py
│   ├── check_audio_durations.py
│   ├── generate_segment_audio.py
│   ├── processor.py
│   ├── segment_transcript.py
│   ├── translate_segments.py
│   ├── validate_video.py
│   └── validation_worker.py
├── docker/
│   ├── Dockerfile
│   └── Dockerfile.validator
├── frontend/
│   ├── public/
│   └── src/
├── processing-lambda-deployed/
│   └── lambda_function.py
├── web-api-update/
│   └── lambda_function.py
├── docs/
│   ├── architecture.mmd
│   ├── architecture.svg
│   └── screenshots/
│       ├── 01-upload-screen.png
│       ├── 02-processing-status.png
│       ├── 03-completed-result.png
│       └── README.md
├── EXPLANATION.md
├── DEPLOYMENT.md
├── README.md
├── *-policy.json
├── validator-task-definition.json
├── api-cors.json
├── s3-cors.json
└── requirements.txt
```

## Application workflow

### 1. Upload

The user selects an MP4 file in the web interface. The frontend requests a new job from the API. The API creates a DynamoDB job record and returns a presigned S3 URL. The browser uploads the video directly to S3 using that URL.

### 2. Validate

The frontend notifies the API that the upload is complete. The API checks the uploaded object and starts the validator ECS task. The validator checks that the input is an MP4 and that the video contains the required media streams. Accepted videos are copied into the `raw/` prefix and the job status is updated.

### 3. Transcribe and translate

Amazon Transcribe processes the source audio. When transcription completes, EventBridge delivers the completion event to the processing Lambda. The Lambda checks the detected language and rejects unsupported non-English source audio. For accepted English input, Amazon Bedrock translates the transcript into Japanese.

### 4. Generate Japanese speech

Amazon Polly generates Japanese neural speech. The audio is saved to the S3 `audio/` prefix, while translated text and processing metadata are also retained in S3.

### 5. Assemble the dubbed video

The processing Lambda launches an ECS Fargate task using the FFmpeg processor image. The worker downloads the original video and generated audio from S3, retains the original video stream, replaces the audio stream with the Japanese narration, and uploads the resulting MP4 to the `finished/` prefix.

### 6. Watch and download

The frontend polls the API for job updates. When processing is complete, the interface displays the Japanese-dubbed video player, translated Japanese text, and a download link.

## Configuration

The application uses environment variables for account- and deployment-specific settings. Do not commit real credentials, account-specific secrets, private keys, or production `.env` files.

### Frontend

Create `frontend/.env.local` from `frontend/.env.example` and set the API base URL:

```dotenv
VITE_API_BASE_URL=https://YOUR_API_ID.execute-api.YOUR_AWS_REGION.amazonaws.com
```

Use the actual API endpoint and stage configured in your AWS account.

### AWS Lambda and ECS

Configure the environment variables required by each handler/task in the AWS console or your deployment process. Examples used by the code include:

- `BUCKET_NAME`
- `TABLE_NAME`
- `AWS_REGION`
- `BEDROCK_MODEL_ID`
- `TARGET_LANGUAGE`
- `POLLY_VOICE_ID`
- `ECS_CLUSTER`
- `ECS_TASK_DEFINITION`
- `ECS_SUBNETS`
- `ECS_SECURITY_GROUP`

The exact required variables differ by component. Refer to the relevant Lambda handler, worker, and ECS task definition before deployment.

### IAM

The repository contains example IAM policy documents. Review and adapt each policy to your own resource names, account, region, and least-privilege requirements. Do not attach broad permissions simply to make deployment work.

## Local development

### Frontend

```powershell
cd frontend
npm install
```

Create `frontend/.env.local` with the API URL, then start the development server:

```powershell
npm run dev
```

### Python dependencies

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

The complete cloud workflow also requires the AWS resources, IAM permissions, container images, environment variables, and event/API integrations described above.

## Security considerations

- Use IAM roles for Lambda and ECS task access instead of embedding long-lived AWS access keys in source code.
- Keep `.env.local`, credentials, private keys, and generated deployment packages out of Git.
- Use presigned S3 URLs with short expiration periods and appropriate content-type restrictions.
- Restrict S3 bucket access and enable appropriate encryption and logging for your environment.
- Scope IAM permissions to the required buckets, prefixes, tables, functions, and ECS resources.
- Review CORS rules and API access controls before exposing the application publicly.
- Avoid uploading confidential or personally identifiable video/audio content to a demo environment.

## Limitations and current scope

- The current application workflow is configured for English source audio and Japanese output.
- The frontend accepts MP4 uploads.
- Translation quality, speech pronunciation, and audio/video timing can vary with source material.
- The repository is not a one-click infrastructure deployment package. Some AWS resources and event integrations must be configured in the AWS account.
- AWS usage may incur charges for storage, API requests, transcription, model inference, speech synthesis, container runtime, and data transfer. Review current AWS pricing before running workloads.

## Future improvements

- Add infrastructure-as-code for repeatable environment provisioning.
- Add configurable target languages and voice selection.
- Add automated tests and CI checks.
- Add job cancellation, retry controls, and richer error reporting.
- Add cost estimation and usage limits.
- Add automated end-to-end deployment documentation.

## License

No license is currently included. Add a license file if you intend to grant others permission to use, modify, and distribute this project.

## Author

**Bryan**  
GitHub: [@bryanwork6099](https://github.com/bryanwork6099)
