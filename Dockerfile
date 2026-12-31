FROM python:3.12-slim

WORKDIR /app
COPY ai_sales_agent ./ai_sales_agent
COPY pyproject.toml README.md ./

# No dependencies to install: standard library only.
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=3s \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health')"

CMD ["python3", "-m", "ai_sales_agent", "serve", "--host", "0.0.0.0", "--port", "8765"]
