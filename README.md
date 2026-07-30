# Video Downloader

Downloader de videos do YouTube com interface web. **Projeto de estudo.**

Baixa na maior resolucao disponivel (unindo streams de video e audio via
ffmpeg) e converte para MP3.

## Stack

| Camada | Tecnologia |
|---|---|
| Extracao | pytubefix |
| Processamento | ffmpeg |
| API | FastAPI |
| Interface | HTML + JS (sem build) |
| Qualidade | ruff, pytest |

## Pre-requisitos

- Python 3.11+
- ffmpeg no PATH

## Instalacao

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements-dev.txt

## Execucao

    uvicorn app.main:app --reload

Acesse http://127.0.0.1:8000

## Desenvolvimento

    ruff check .
    ruff format .
    pytest

## Nota tecnica

Acima de 720p o YouTube entrega video e audio em streams separadas
(DASH). Obter a "maior resolucao" exige baixar ambas e uni-las com
ffmpeg - streams progressive (arquivo unico) sao limitadas a 720p.

## Aviso

Uso educacional. O download de conteudo de terceiros pode violar os
Termos de Servico do YouTube e a legislacao de direitos autorais.
