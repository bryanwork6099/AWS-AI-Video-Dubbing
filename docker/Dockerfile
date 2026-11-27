FROM python:3.12-slim

# Install FFmpeg
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY app/processor.py .

# Create non-root user
RUN useradd --create-home --uid 10001 appuser && \
    chown -R appuser:appuser /app

# Run as non-root user
USER 10001

ENTRYPOINT ["python", "processor.py"]
