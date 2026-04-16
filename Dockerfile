FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PROMPTS_ROOT=/repo
ENV MCP_HOST=0.0.0.0
ENV MCP_PORT=8001
ENV MCP_TRANSPORT=streamable-http
ENV MCP_STREAMABLE_HTTP_PATH=/mcp

WORKDIR /app

RUN apt-get update \
    && apt-get install --no-install-recommends -y git ca-certificates openssh-client \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/bash app

COPY pyproject.toml README.md /app/
COPY src /app/src

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -e . \
    && chown -R app:app /app

USER app

EXPOSE 8001

CMD ["python", "-m", "markdown_prompts_mcp"]
