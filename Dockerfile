# 二段建置(容器紅線:禁止執行時才編譯)
# 第一段:在有編譯工具的映像裡裝好相依,產出 venv
FROM python:3.13-slim AS build
WORKDIR /build
COPY requirements.txt .
RUN python -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements.txt

# 第二段:只帶 venv 與程式碼,以非 root 身分執行
FROM python:3.13-slim
ENV PATH="/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --system --uid 10001 --home /app apppulse \
 && mkdir -p /data/uploads && chown apppulse:apppulse /data/uploads
# ↑ 具名 volume 第一次掛上時會沿用映像裡這個目錄的擁有者,非 root 才寫得進去
WORKDIR /app
COPY --from=build /venv /venv
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini docker-entrypoint.sh ./
USER apppulse
EXPOSE 8000
# healthcheck 用 python 打自己:slim 映像沒有 curl/wget。
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/feedback/healthz', timeout=4).status == 200 else 1)"
ENTRYPOINT ["./docker-entrypoint.sh"]
