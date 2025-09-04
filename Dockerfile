FROM python:3.10-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create necessary directories
RUN mkdir -p output logs .cache && \
    chmod -R 777 output logs .cache

# Set environment variables
ENV AI_IMAGE_DEBUG=false
ENV AI_IMAGE_HOST=0.0.0.0
ENV AI_IMAGE_PORT=8000
ENV AI_IMAGE_MAX_WORKERS=2
ENV AI_IMAGE_LOG_LEVEL=INFO

# Expose the port the app runs on
EXPOSE 8000

# Create non-root user
RUN useradd -m appuser
USER appuser

# Run the application
CMD ["python", "server.py"]
