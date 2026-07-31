# Imagem do backend (FastAPI + ffmpeg).
#
# O frontend NAO entra aqui: web/ e uma aplicacao Next.js separada, que
# vai para a Vercel. Esta imagem carrega so a API.
#
# python:3.12-slim, e nao alpine: o pydantic-core distribui wheels
# compiladas para glibc. Em alpine (musl) o pip cairia para compilar do
# fonte, exigindo toolchain Rust e multiplicando o tempo de build.

FROM python:3.12-slim

# ffmpeg e requisito de runtime, nao dependencia Python - sem ele
# nenhum job conclui, e o /api/saude passa a reportar "degradado".
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# As dependencias entram antes do codigo de proposito: elas mudam com
# muito menos frequencia, entao esta camada fica em cache e um deploy
# que so altera app/ nao reinstala nada.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

# Usuario sem privilegio. O processo baixa arquivos da internet e passa
# nomes derivados deles para o ffmpeg - nao ha motivo para ser root.
RUN useradd --create-home --uid 10001 aplicacao \
    && mkdir -p /app/downloads \
    && chown -R aplicacao:aplicacao /app
USER aplicacao

EXPOSE 8000

# --workers 1 e obrigatorio, nao preferencia: os jobs vivem em um
# dicionario em memoria (ver app/jobs.py). Com mais de um worker, o
# polling procuraria jobs em processos que nao os criaram.
#
# $PORT e injetado pela plataforma; 8000 e o padrao para rodar local.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
