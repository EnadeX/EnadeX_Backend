# API FastAPI read-only do ENADE-Time Distribuído (Fase 5 — empacotamento), em modo avulso.
#
# No EnadeX o código é o pacote `enade_time` (os módulos importam `enade_time.api.*`, decisão D12), então a
# imagem recria esse pacote: enade_time/__init__.py + enade_time/api/. Build a partir da pasta enade_time/
# (o contexto do docker-compose.yml), não de dentro de api/:
#     docker build -f api/Dockerfile -t enade-api .
#
# Uso normal: `docker compose --profile api up -d --build` (ver docker-compose.yml).
# Em produção (enadex.org) quem serve estas rotas é a API central do EnadeX, não esta imagem.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependências primeiro: camada cacheada enquanto o requirements não mudar.
COPY api/requirements.txt /app/enade_time/api/requirements.txt
RUN pip install --no-cache-dir -r /app/enade_time/api/requirements.txt

# Só o pacote da API: nada de ETL, scripts ou dados.
COPY __init__.py /app/enade_time/__init__.py
COPY api/ /app/enade_time/api/

# Não roda como root.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000

# Sem --reload: em container o código não é montado do host.
CMD ["python", "-m", "uvicorn", "enade_time.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
