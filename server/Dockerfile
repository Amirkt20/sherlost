# Three images from one file: "api" is small, "worker" carries the vision models, "demo" adds the demo photos.
# Built from the top folder:  docker build -f server/Dockerfile --target api .

FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore
WORKDIR /app
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sherlost

FROM base AS api
COPY server/requirements/api.txt requirements/
RUN pip install -r requirements/api.txt
COPY server/migrations migrations
COPY server/sherlost sherlost
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=4s --start-period=30s --start-interval=1s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/readyz', timeout=3)"]
CMD ["uvicorn", "--factory", "sherlost.api.main:build", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--timeout-graceful-shutdown", "20"]

FROM api AS demo
COPY demo /demo
ENV DEMO_DIR=/demo
CMD ["python", "-m", "sherlost.demo"]

# The models are built once and then only copied, so a new worker starts in seconds.
# When the folder models/ already holds them, nothing is downloaded.
FROM base AS models
RUN pip install numpy==2.5.3 onnx==1.24.0
COPY tools/build_models.py .
COPY model[s] /models
RUN python build_models.py /models

FROM base AS worker
ENV ORT_DISABLE_TELEMETRY=1
COPY server/requirements/api.txt server/requirements/worker.txt requirements/
RUN pip install -r requirements/worker.txt && pip install --no-deps rapidocr-onnxruntime==1.2.3
COPY --from=models /models models
COPY server/migrations migrations
COPY server/sherlost sherlost
USER 10001
EXPOSE 9000
HEALTHCHECK --interval=10s --timeout=4s --start-period=60s --start-interval=2s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:9000/healthz', timeout=3)"]
CMD ["python", "-m", "sherlost.worker"]
