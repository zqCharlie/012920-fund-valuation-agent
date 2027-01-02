# S3-07：实时刷新服务镜像（可选；默认仅监听回环，外露时必须设置 FV_API_TOKEN）
FROM python:3.11.9-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY . .
EXPOSE 8765
ENV FV_API_TOKEN=""
CMD ["python3", "src/realtime_server.py", "--host", "0.0.0.0", "--port", "8765"]
