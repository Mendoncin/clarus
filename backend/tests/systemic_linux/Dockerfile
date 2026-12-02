FROM python:3.13-slim
COPY requirements.txt requirements-dev.txt /build/
RUN python -m pip install --no-cache-dir -r /build/requirements-dev.txt kombu==5.6.2 redis==6.4.0
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/src/backend
USER 10001:10001
WORKDIR /src/backend
