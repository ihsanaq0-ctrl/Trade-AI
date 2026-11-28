# NOTE: Trade-AI connects to MetaTrader 5 Desktop, which is Windows-only.
# This Dockerfile cannot run MetaTrader5 on Linux; host the backend on a
# Windows Server VM / desktop alongside the MetaTrader 5 terminal (port 8002).
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8002

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002"]
