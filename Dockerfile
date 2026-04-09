FROM mcr.microsoft.com/playwright/python:v1.42.0-jammy

ENV PORT=8000
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Install Python deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Download the bare chromium engine binaries
RUN playwright install chromium

# Copy our entire Python project tree
COPY . .

# Start Production ASGI Server
CMD uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}
