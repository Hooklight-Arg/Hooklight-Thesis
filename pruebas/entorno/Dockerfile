FROM mcr.microsoft.com/playwright:v1.65.1-noble
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv postgresql-client libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY requirements*.txt /tmp/requisitos/
RUN python3 -m venv /opt/qa && /opt/qa/bin/pip install --no-cache-dir -r /tmp/requisitos/requirements-dev.txt
ENV PATH="/opt/qa/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8
WORKDIR /repo/pruebas
