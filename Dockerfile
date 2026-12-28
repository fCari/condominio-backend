FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY scripts scripts
USER 65534
EXPOSE 8080
HEALTHCHECK CMD ["python", "-m", "app.main", "--healthcheck"]
CMD ["python", "-m", "app.main"]
