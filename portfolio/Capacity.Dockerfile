FROM python:3.13.6-slim
WORKDIR /app
COPY requirements-api.lock .
RUN python -m pip install --no-cache-dir --require-hashes -r requirements-api.lock
COPY sentinel sentinel
COPY portfolio/inputs portfolio/inputs
COPY tests/portfolio_capacity.py tests/portfolio_capacity.py
CMD ["python", "tests/portfolio_capacity.py", "--require-cgroup"]
