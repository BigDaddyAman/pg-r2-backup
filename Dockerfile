FROM python:3.14-slim-trixie AS builder

RUN pip install --upgrade pip setuptools wheel

COPY requirements.txt /app/requirements.txt

RUN pip install --prefix=/install -r /app/requirements.txt

FROM python:3.14-slim-trixie

ENV PYTHONUNBUFFERED=1

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        wget \
        ca-certificates && \
    mkdir -p /etc/apt/keyrings && \
    wget -qO /etc/apt/keyrings/postgres.asc \
        https://www.postgresql.org/media/keys/ACCC4CF8.asc && \
    echo "deb [signed-by=/etc/apt/keyrings/postgres.asc] https://apt.postgresql.org/pub/repos/apt trixie-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends \
        postgresql-client-18 \
        gzip && \
    rm -rf /var/lib/apt/lists/*

COPY --from=builder /install /usr/local

COPY main.py config.py /app/
COPY backup/*.py /app/backup/

WORKDIR /app

RUN groupadd --gid 10001 backupapp && \
    useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin backupapp && \
    chown backupapp:backupapp /app

USER 10001:10001

CMD ["python", "main.py"]
