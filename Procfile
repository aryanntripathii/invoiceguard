# --proxy-headers/--forwarded-allow-ips is only safe behind Render's reverse proxy.
# It lets request.client.host reflect the real visitor IP (rate limits / demo sessions).
web: uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'
