# Build from the repository root. Runtime images copy only their own inputs.
FROM python:3.14-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

FROM base AS checks
COPY demo/isolation/roles.py /app/roles.py
ENTRYPOINT ["python", "-I", "/app/roles.py"]

FROM base AS sender
COPY backend/requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/requirements.txt
COPY backend/app /app/backend/app
COPY backend/alembic /app/backend/alembic
COPY backend/alembic.ini /app/backend/alembic.ini
COPY demo/control.py demo/identities.py demo/lending_api.py demo/loan_data.py demo/raw_worker.py demo/seed.py /app/demo/
COPY demo/fixtures/loans.json /app/demo/fixtures/
COPY demo/isolation/sender.py /app/sender.py
# Named volumes inherit the initial directories and their group ownership.
RUN mkdir /state /trusted /journal /partner /reviewer \
    && touch /state/.keep /trusted/.keep /journal/.keep /partner/.keep /reviewer/.keep \
    && chown 10001:10000 /state /trusted /journal \
    && chown 10001:10003 /partner \
    && chown 10001:10004 /reviewer \
    && chmod 0700 /state /trusted \
    && chmod 2770 /journal \
    && chmod 2750 /partner /reviewer
USER 10001:10000
ENTRYPOINT ["python", "/app/sender.py"]
