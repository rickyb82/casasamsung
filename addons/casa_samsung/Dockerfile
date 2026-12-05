FROM python:3.14-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium xvfb x11vnc novnc websockify openbox fonts-liberation ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir aiohttp==3.14.5 playwright==1.58.0
COPY app /app
WORKDIR /app
ENV PYTHONUNBUFFERED=1
CMD ["python", "/app/launch.py"]
