FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m twiggy && mkdir /state && chown twiggy /state
COPY *.py index.html client.js theme.css biryani.webp ./
COPY photos ./photos
COPY data ./data
ENV DB_PATH=/state/twiggy.db PYTHONDONTWRITEBYTECODE=1
USER twiggy
CMD ["sh","-c","exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
