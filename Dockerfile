FROM python:3.12-slim
WORKDIR /bot
ENV PYTHONUNBUFFERED=1 TZ=Europe/Stockholm
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY config.example.yaml patterns.example.yaml ./
HEALTHCHECK --interval=60s --timeout=10s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/api/status',timeout=8)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
