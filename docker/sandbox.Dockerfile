FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir tree-sitter-language-pack==1.14.3

RUN useradd --create-home --uid 1000 sandbox

COPY src/__init__.py /app/src/__init__.py
COPY src/analysis/ /app/src/analysis/
COPY src/container/ /app/src/container/

RUN chown -R sandbox:sandbox /app

USER sandbox

ENV PYTHONPATH=/app
ENV PYTHONDONTWRITEBYTECODE=1

ENTRYPOINT ["python", "-m", "src.container.sandbox_entrypoint"]
