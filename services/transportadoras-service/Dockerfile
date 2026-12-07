# Build a partir da RAIZ do repositório (precisa do pacote comum/):
#   docker build -f services/transportadoras-service/Dockerfile .
FROM python:3.12.7-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY comum/ /opt/comum/
# Versões exatas (BUG-LOG-001): sem o -c, cada build baixava a mais nova de tudo.
RUN pip install -c /opt/comum/versoes-fixas.txt /opt/comum

COPY services/transportadoras-service/transportadoras/ ./transportadoras/

RUN useradd --uid 1000 --create-home appuser
USER appuser

EXPOSE 8109
CMD ["uvicorn", "transportadoras.main:app", "--host", "0.0.0.0", "--port", "8109"]
