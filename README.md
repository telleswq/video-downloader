# Video Downloader

Downloader de videos do YouTube com interface web. **Projeto de estudo.**

Baixa na maior resolucao disponivel (unindo streams de video e audio via
ffmpeg) e converte para MP3.

## Stack

| Camada        | Tecnologia                              |
| ------------- | --------------------------------------- |
| Extracao      | pytubefix                               |
| Processamento | ffmpeg                                  |
| API           | FastAPI                                 |
| Interface     | Next.js 16, TypeScript, Tailwind CSS v4 |
| Qualidade     | ruff, pytest, ESLint                    |

A API e a interface sao duas aplicacoes separadas: o backend expoe
apenas JSON, e o frontend consome esses endpoints por HTTP.

## Pre-requisitos

- Python 3.11+
- Node.js 20+
- ffmpeg no PATH

## Instalacao

Backend:

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements-dev.txt

Frontend:

    cd web
    npm install

## Execucao

Sao dois processos. Em terminais separados:

    uvicorn app.main:app --reload          # API em :8000

    cd web && npm run dev                  # interface em :3000

Acesse http://localhost:3000. A documentacao interativa da API fica em
http://127.0.0.1:8000/docs.

> O backend roda em um unico processo de proposito. Os jobs vivem em
> memoria, entao subir com `--workers` faria o polling procurar jobs em
> processos que nao os criaram.

## Configuracao

Todo ajuste do backend passa por variaveis de ambiente com prefixo `VD_`
(ou um `.env` na raiz) - ver `app/config.py`:

| Variavel                       | Padrao                         | O que faz                       |
| ------------------------------ | ------------------------------ | ------------------------------- |
| `VD_AUDIO_BITRATE`             | `192k`                         | Bitrate do audio convertido     |
| `VD_PREFERIR_H264`             | `true`                         | Compatibilidade sobre resolucao |
| `VD_CLIENTES_YOUTUBE`          | `["ANDROID_VR","WEB","TV","MWEB"]` | Clientes tentados, em ordem |
| `VD_MAX_DOWNLOADS_SIMULTANEOS` | `3`                            | Downloads em paralelo           |
| `VD_MAX_JOBS_EM_ANDAMENTO`     | `20`                           | Teto da fila (acima disso, 429) |
| `VD_TTL_JOBS_SEGUNDOS`         | `3600`                         | Validade do job e dos arquivos  |
| `VD_TIMEOUT_FFMPEG`            | `600`                          | Timeout do ffmpeg em segundos   |

O frontend usa `NEXT_PUBLIC_API_URL` (ver `web/.env.local.example`).

### Compatibilidade x resolucao

O YouTube vem entregando as resolucoes mais altas **apenas em AV1**, um
codec que os navegadores atuais e o VLC reproduzem, mas o QuickTime,
players de hardware antigos e boa parte das TVs nao. Um arquivo que
baixa certo e nao abre e o pior resultado possivel.

Por isso `VD_PREFERIR_H264=true` e o padrao: escolhemos a maior
resolucao em H.264, que toca em qualquer lugar - na pratica, 720p.
Para aceitar AV1 e obter 1080p ou mais:

    VD_PREFERIR_H264=false

Reencodar AV1 para H.264 nao e alternativa: custaria minutos de CPU por
video e degradaria a imagem.

### Quando a extracao parar de funcionar

O pytubefix quebra quando o YouTube muda - e ele muda. Por isso a
extracao tenta varios clientes em ordem e cai para o proximo quando um
falha. A falha tipica (`SABRError`, PoToken) so aparece no meio do
download, com as streams ja listadas, entao nao ha como escolher o
cliente certo antes de tentar.

Se todos falharem, `tools/diagnostico_clientes.py` mostra quais
respondem hoje; ajuste a ordem em `VD_CLIENTES_YOUTUBE`.

## API

| Metodo   | Rota                              | Resposta                     |
| -------- | --------------------------------- | ---------------------------- |
| `GET`    | `/api/saude`                      | Status, versao, ffmpeg       |
| `POST`   | `/api/jobs`                       | `202` com o id do job        |
| `GET`    | `/api/jobs/{id}`                  | Progresso e resultado        |
| `DELETE` | `/api/jobs/{id}`                  | `204`, descarta o job        |
| `GET`    | `/api/jobs/{id}/arquivos/{nome}`  | O arquivo gerado             |

A entrega de arquivo e subordinada ao job: o nome precisa constar em
`arquivos`, ou seja, foi produzido pelo servidor e nao proposto pelo
cliente.

## Desenvolvimento

    ruff check .
    pytest

    cd web && npm run lint && npm run build

## Nota tecnica

Acima de 720p o YouTube entrega video e audio em streams separadas
(DASH). Obter a "maior resolucao" exige baixar ambas e uni-las com
ffmpeg - streams progressive (arquivo unico) sao limitadas a 720p.

O merge usa `-c:v copy`: o video nao e reencodado, entao a operacao e
quase instantanea e sem perda. O audio so e reencodado quando vem em
Opus/WebM, que o container mp4 nao carrega de forma compativel.

## Limitacoes conhecidas

Sao deliberadas, dado o escopo de estudo:

- **Estado em memoria.** Jobs vivem em um dicionario e somem no restart.
  Producao usaria Redis ou Postgres; a interface do repositorio foi
  desenhada para que a troca fique contida em `app/jobs.py`.
- **Worker em BackgroundTasks.** Roda no mesmo processo da API. Nao ha
  retomada apos queda, e `DELETE` descarta o job sem interromper uma
  thread ja em execucao.
- **Sem autenticacao.** Qualquer um com acesso a porta cria jobs. O
  destino e uso local.

## Aviso

Uso educacional. O download de conteudo de terceiros pode violar os
Termos de Servico do YouTube e a legislacao de direitos autorais.
