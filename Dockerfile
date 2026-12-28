FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RELAY_CONTAINER=1 RELAY_DB=/data/history.sqlite3
WORKDIR /app
COPY requirements.txt ./
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libstdc++6 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt
ARG WITH_LLM=0
RUN if [ "$WITH_LLM" = "1" ]; then \
    pip install --no-cache-dir "https://github.com/abetlen/llama-cpp-python/releases/download/v0.3.19/llama_cpp_python-0.3.19-cp312-cp312-linux_x86_64.whl#sha256=ca1b372a3f5b30dcd0a73179a33b0f675adbb805bc64f6f656f208a71ff631d4"; fi
RUN mkdir /data && chown 10001:10001 /data
COPY relaytrace/ relaytrace/
COPY web/ web/
COPY samples/fleet.log samples/late-ack.log samples/
USER 10001:10001
EXPOSE 8787
HEALTHCHECK --interval=15s --timeout=4s --start-period=5s --retries=3 CMD ["python","-c","import urllib.request;urllib.request.urlopen('http://127.0.0.1:8787/api/info',timeout=2).read()"]
CMD ["python","-m","relaytrace","serve","--port","8787"]
