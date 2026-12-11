FROM python:3.12-slim
WORKDIR /app
COPY app.py ./
COPY static ./static
RUN mkdir -p /app/data && chown -R 10001:10001 /app
USER 10001:10001
ENV CRM_HOST=0.0.0.0 CRM_DB=/app/data/crm.sqlite3 PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
VOLUME ["/app/data"]
CMD ["python","app.py"]
