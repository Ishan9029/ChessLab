FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends stockfish \
    && rm -rf /var/lib/apt/lists/*
COPY requirements-base.txt .
RUN pip install --no-cache-dir -r requirements-base.txt
COPY . .
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 \
    STOCKFISH_PATH=/usr/games/stockfish CHESSLAB_PUBLIC_DEMO=1 \
    MAX_CONCURRENT_GAMES=1 CHESSLAB_UCI_HASH_MB=16 CHESSLAB_UCI_THREADS=1
RUN useradd --create-home --uid 10001 chesslab && chown -R chesslab:chesslab /app
USER chesslab
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn server.main:app --host 0.0.0.0 --port ${PORT:-8000} --ws-max-size 65536 --limit-concurrency 30"]
