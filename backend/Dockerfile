FROM python:3.11-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./backend/
COPY database/ ./database/
COPY docs/ ./docs/
WORKDIR /srv/backend
RUN useradd -m app && mkdir -p uploads && chown -R app /srv
USER app
EXPOSE 8000
# Migrate, seed fictional demo data if the DB is empty, then serve.
CMD ["sh", "-c", "python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
