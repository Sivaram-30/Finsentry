FROM python:3.11-slim

WORKDIR /service

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
RUN mkdir -p /service/artifacts /var/lib/finsentry

ENV FINSENTRY_DB_PATH=/var/lib/finsentry/finsentry.db

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]