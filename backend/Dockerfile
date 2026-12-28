FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY pyproject.toml .
RUN pip install --no-cache-dir --root-user-action=ignore ".[test]"
COPY . .
RUN useradd --uid 10001 --create-home app && mkdir -p /data/raw /exchange && chown -R app /data /exchange
USER app
