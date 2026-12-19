FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080 \
    EXPOSURE_STATE_DIR=/data

WORKDIR /app
COPY exposure/ /app/exposure/
RUN mkdir -p /data

EXPOSE 8080
CMD ["python", "-m", "exposure"]
