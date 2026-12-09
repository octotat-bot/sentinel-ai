FROM python:3.13.6-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
WORKDIR /app
COPY requirements-hosted.lock .
RUN python -m pip install --no-cache-dir --require-hashes -r requirements-hosted.lock
COPY sentinel sentinel
COPY portfolio/inputs portfolio/inputs
RUN python -m compileall -q sentinel
USER 10001:10001
EXPOSE 10000
CMD ["sh","-c","exec python -m uvicorn sentinel.hosted:app_factory --factory --host 0.0.0.0 --port \"${PORT:-10000}\" --workers 1 --limit-concurrency 24 --backlog 32 --timeout-keep-alive 3 --no-proxy-headers --no-access-log"]
