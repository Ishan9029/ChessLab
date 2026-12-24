FROM node:20-alpine AS frontend
WORKDIR /web
# optional React build; static/ is the default UI
COPY static ./static

FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends stockfish \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONPATH=/app
ENV STOCKFISH_PATH=/usr/games/stockfish
ENV MAX_CONCURRENT_GAMES=2
EXPOSE 8000
CMD uvicorn server.main:app --host 0.0.0.0 --port ${PORT:-8000}
