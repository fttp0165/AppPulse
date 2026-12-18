#!/bin/sh
# 啟動前先把資料庫升到最新版本,再起 web。
# migration 失敗就不起 web(set -e):寧可容器起不來,也不要用舊 schema 跑新程式。
set -e
alembic upgrade head
# --proxy-headers + forwarded-allow-ips:信任 gateway 帶來的 X-Forwarded-*,
# 只信 cats-edge 這段私有網段的來源(gateway 在那裡)。
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 \
  --proxy-headers --forwarded-allow-ips "${APPPULSE_TRUSTED_PROXIES:-172.16.0.0/12}"
