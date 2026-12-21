FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 app
COPY manage.py .
COPY config/ config/
COPY escritorio/ escritorio/
COPY cbs_core/ cbs_core/
RUN python manage.py collectstatic --noinput && mkdir -p /app/private_media && chmod 700 /app/private_media && chown -R app:app /app
USER app
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 120"]
