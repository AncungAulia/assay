# Runtime for the validator-side services (targets + proxy). Hunters do NOT use this image.
FROM python:3.12-slim
RUN pip install --no-cache-dir "fastapi>=0.115" "uvicorn>=0.30" "httpx>=0.27" "pydantic>=2.7"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
