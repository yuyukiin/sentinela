FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src src
COPY web web
RUN pip install --no-cache-dir .
USER nobody
ENV SENTINELA_PUBLICO=1 PORT=8000
CMD ["sh", "-c", "exec uvicorn sentinela.interfaces.api:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'"]
