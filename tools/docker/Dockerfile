# Linux test environment for the skills in this repo (mirrors where Claude runs them).
#   docker build -t claude-skills-test tools/docker
#   tools/run-in-docker.sh pytest pdf-to-azw3/tests -q
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS=--no-sandbox \
    PIP_BREAK_SYSTEM_PACKAGES=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        calibre poppler-utils fonts-dejavu-core default-jre-headless \
        python3 python3-pip python3-bs4 python3-lxml python3-pil python3-reportlab python3-matplotlib python3-pytest \
        zip unzip curl ca-certificates xvfb libegl1 libopengl0 libxkbcommon0 \
    && rm -rf /var/lib/apt/lists/*
RUN pip3 install --no-cache-dir epubcheck || true
WORKDIR /repo
