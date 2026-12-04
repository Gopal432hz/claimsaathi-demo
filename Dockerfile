FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends nodejs && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PORT=8080
CMD ["sh","-c","PORT=8081 node mock-api.js & cd app && uvicorn server:app --host 0.0.0.0 --port ${PORT}"]
