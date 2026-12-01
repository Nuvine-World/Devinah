FROM python:3.12-slim

# Non-root user.
RUN useradd -m -u 1000 user
USER user
ENV PATH="/home/user/.local/bin:$PATH" \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY --chown=user pyproject.toml ./
COPY --chown=user src ./src
RUN pip install --no-cache-dir .

# Writable locations for SQLite, uploads and caches.
ENV DEVINAH_LIBRARY_DIR=/app/data/knowledge_base \
    DEVINAH_STATE_DIR=/app/data/.devinah \
    DEVINAH_ALLOW_REGISTRATION=true
RUN mkdir -p /app/data/knowledge_base /app/data/.devinah

# Small demo library (the full collection is not published).
COPY --chown=user demo_library/ /app/data/knowledge_base/

# Render injects PORT; default for local runs.
ENV PORT=10000
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn devinah.main:create_app --factory --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips '*'"]