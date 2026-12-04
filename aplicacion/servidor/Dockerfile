FROM python:3.12-slim
ARG SOURCE_REVISION=unknown
LABEL org.opencontainers.image.revision=$SOURCE_REVISION

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY api/app /app/app
COPY scripts /app/scripts

EXPOSE 8010

# The application resolves proxy hops itself for IP rate limiting.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8010", "--no-proxy-headers"]
