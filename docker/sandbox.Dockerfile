FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir tree-sitter-language-pack==1.14.3

COPY src/ /app/src/

ENV PYTHONPATH=/app

ENTRYPOINT ["python", "-m", "src.container.sandbox_entrypoint"]
