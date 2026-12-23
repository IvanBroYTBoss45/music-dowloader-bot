FROM denoland/deno:bin AS deno

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Deno JS runtime для решения JS-челленджей YouTube в yt-dlp
COPY --from=deno /deno /usr/local/bin/deno

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Путь к cookies.txt для YouTube (можно переопределить через переменную окружения на хостинге)
ENV YT_COOKIES_FILE=/app/cookies.txt

CMD ["python", "test.py"]
