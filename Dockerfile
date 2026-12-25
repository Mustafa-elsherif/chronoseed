FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt pyproject.toml README.md LICENSE ./
COPY chronoseed chronoseed
COPY mobile mobile
RUN pip install . && useradd --system --no-create-home relay
USER relay
EXPOSE 10000
CMD ["chronoseed-relay","--host","0.0.0.0"]
