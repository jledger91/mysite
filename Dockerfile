FROM python:3.13-slim

RUN apt-get update && apt-get install -y \
    tox \
    postgresql \
    curl \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.12.3 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH="/app/src"

RUN mkdir /app
COPY pyproject.toml uv.lock /app/
COPY packages /app/packages

WORKDIR /app

ARG DEPLOYMENT_ENVIRONMENT=production
ENV DEPLOYMENT_ENVIRONMENT=$DEPLOYMENT_ENVIRONMENT
# The uv cache is mounted, not kept in the image: it would double its size.
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "$DEPLOYMENT_ENVIRONMENT" = "local" ]; then \
        uv sync --locked; \
    else \
        uv sync --locked --no-dev; \
    fi

ADD src /app/src
WORKDIR /app/src

ADD entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]

CMD ["runserver"]
