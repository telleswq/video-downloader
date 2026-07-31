# Video Downloader

Baixa vídeos do YouTube na melhor qualidade que realmente reproduz, com
interface web e acompanhamento de progresso. **Projeto de estudo.**

## Por que isso não é trivial

Baixar um vídeo do YouTube "na máxima qualidade" parece um problema
resolvido. Não é — e este projeto existe para enfrentar as três razões
disso:

**O arquivo único não passa de 720p.** Acima disso o YouTube entrega
vídeo e áudio em streams separadas (DASH). Obter 1080p ou 4K exige
baixar as duas e uni-las com ffmpeg. Downloaders ingênuos pegam a stream
progressive, entregam 720p e chamam de qualidade máxima.

**As resoluções mais altas vêm em AV1, que muita coisa não reproduz.**
Navegadores atuais e o VLC tocam AV1; QuickTime, players de hardware
antigos e boa parte das TVs não. Um arquivo que baixa certo e não abre é
o pior resultado possível — então o padrão aqui é privilegiar
compatibilidade, com o trade-off exposto em uma variável de ambiente.

**A extração quebra sozinha.** O YouTube passou a exigir PoToken no
cliente WEB, e as streams de alta resolução falham no meio do download
com `SABRError` mesmo tendo sido listadas normalmente. Não dá para
escolher o cliente certo antes de tentar: a única saída é tentar vários
em ordem e cair para o próximo.

O resto — API, fila, interface — é a estrutura mínima para que isso seja
utilizável sem virar um script solto.

## Começando

**Pré-requisitos:** Python 3.11+, Node.js 20+ e ffmpeg no PATH.

```bash
# Backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload          # API em :8000
```

```bash
# Frontend, em outro terminal
cd web
npm install
cp .env.local.example .env.local
npm run dev                            # interface em :3000
```

Abra http://localhost:3000, cole uma URL do YouTube e escolha o formato
(MP4, MP3 ou ambos). A documentação interativa da API fica em
http://127.0.0.1:8000/docs.

![Interface do Video Downloader: formulário com o formato "Ambos" selecionado e um card de download concluído](docs/interface.jpg)

*Um job concluído com o formato "Ambos": thumbnail, autor, resolução e
duração vêm dos metadados do vídeo, e os dois arquivos ficam prontos
para baixar — MP4 de 275.4 MB e MP3 de 14.5 MB.*

> **São dois processos, e o backend precisa ser único.** Os jobs vivem
> em memória: subir com `--workers` faria o polling procurar jobs em
> processos que não os criaram.

Sem ffmpeg nada conclui. `GET /api/saude` reporta a ausência para que a
interface avise na abertura, em vez de deixar cada job falhar depois de
já ter baixado as streams.

## O que acontece em um download

1. `POST /api/jobs` valida a URL e responde `202` com um id. O trabalho
   roda em background; o cliente acompanha por polling a cada ~800 ms.
2. A extração tenta os clientes do pytubefix em ordem até um entregar as
   streams.
3. Baixa o áudio (0–30% da barra) e o vídeo (30–90%), cada um com
   timeout próprio, dentro de `downloads/{job_id}/`.
4. Une os dois com ffmpeg usando `-c:v copy` — sem reencodar o vídeo,
   então é quase instantâneo e sem perda. O áudio também é copiado
   quando já vem em mp4/AAC; só é reencodado quando o YouTube entrega
   Opus em WebM, que o container mp4 não carrega de forma amplamente
   compatível. A saída leva `+faststart`, para que comece a tocar antes
   do download terminar.
5. Se o formato pedido incluir áudio, converte para MP3 com libmp3lame.
6. Os temporários são apagados; em caso de falha, a pasta inteira do job
   vai embora, inclusive saídas parciais.

Os 10% finais da barra cobrem merge e conversão, que não têm progresso
granular disponível. As faixas são atribuídas por fase justamente para
que a barra nunca ande para trás.

Cada job trabalha em sua própria pasta porque derivar nomes apenas do
título fazia dois jobs do mesmo vídeo colidirem: a limpeza de um apagava
o temporário que o ffmpeg do outro ainda lia, e o `skip_existing` do
pytubefix podia "concluir" um download sem baixar nada, reusando o
arquivo remanescente do outro.

## Qualidade x compatibilidade

`VD_PREFERIR_H264=true` é o padrão: entre as streams disponíveis,
escolhe a maior resolução em H.264 (`avc1`), que toca em qualquer lugar
— na prática, 720p. Para aceitar AV1 e obter 1080p ou mais:

```bash
VD_PREFERIR_H264=false
```

Se não existir nenhuma stream H.264, a seleção cai para a maior
resolução disponível mesmo com a preferência ligada — melhor um arquivo
em AV1 do que arquivo nenhum.

Reencodar AV1 para H.264 não é alternativa: custaria minutos de CPU por
vídeo e degradaria a imagem.

## Quando a extração parar de funcionar

O pytubefix quebra quando o YouTube muda — e ele muda. Por isso a
extração percorre `VD_CLIENTES_YOUTUBE` em ordem e cai para o próximo
quando um falha. Entre uma tentativa e outra a pasta do job é limpa,
para que a stream truncada de um cliente não seja confundida com o
download completo do seguinte.

`ANDROID_VR` vem primeiro por ser o que hoje entrega 1080p ou mais sem
PoToken. Os demais são rede de segurança.

Se todos falharem:

```bash
python tools/diagnostico_clientes.py
```

O script mostra quais clientes respondem hoje e em que resolução;
ajuste a ordem em `VD_CLIENTES_YOUTUBE`. A lista de nomes aceitos está
em `app/config.py` — um typo falha na inicialização com mensagem clara,
em vez de virar um "vídeo indisponível" enganoso em runtime.

## Configuração

Todo ajuste do backend passa por variáveis de ambiente com prefixo `VD_`
(ou um arquivo `.env` na raiz). A configuração é validada na
inicialização, não em runtime — ver `app/config.py`.

| Variável                       | Padrão                              | O que faz                                        |
| ------------------------------ | ----------------------------------- | ------------------------------------------------ |
| `VD_PASTA_DOWNLOADS`           | `<raiz>/downloads`                  | Onde cada job grava seus arquivos                |
| `VD_AUDIO_BITRATE`             | `192k`                              | Bitrate do áudio reencodado (MP3 e AAC)          |
| `VD_TAMANHO_MAX_NOME`          | `80`                                | Limite de caracteres do nome derivado do título   |
| `VD_PREFERIR_H264`             | `true`                              | Compatibilidade acima de resolução               |
| `VD_CLIENTES_YOUTUBE`          | `["ANDROID_VR","WEB","TV","MWEB"]`  | Clientes tentados na extração, em ordem          |
| `VD_TIMEOUT_FFMPEG`            | `600`                               | Timeout do ffmpeg, em segundos                   |
| `VD_TIMEOUT_DOWNLOAD`          | `60`                                | Timeout de cada requisição HTTP do download      |
| `VD_TENTATIVAS_DOWNLOAD`       | `2`                                 | Retentativas do pytubefix por stream             |
| `VD_MAX_DOWNLOADS_SIMULTANEOS` | `3`                                 | Downloads em paralelo                            |
| `VD_MAX_JOBS_EM_ANDAMENTO`     | `20`                                | Teto da fila; acima disso a API responde `429`   |
| `VD_TTL_JOBS_SEGUNDOS`         | `3600`                              | Validade do job e dos seus arquivos              |
| `VD_MAX_JOBS`                  | `500`                               | Teto de jobs em memória, mesmo dentro do TTL     |
| `VD_CORS_ORIGINS`              | `["http://localhost:3000","http://127.0.0.1:3000"]` | Origens liberadas para o frontend |

Os timeouts não são zelo decorativo: sem eles, uma conexão travada
seguraria uma thread para sempre, e o threadpool que atende os downloads
é o mesmo que atende o polling de status. `VD_CORS_ORIGINS` é lista
explícita, nunca `*` — com `*`, qualquer site aberto no navegador do
usuário poderia disparar downloads nesta máquina.

O frontend usa duas variáveis (ver `web/.env.local.example`):

| Variável               | Padrão                  | O que faz                                      |
| ---------------------- | ----------------------- | ---------------------------------------------- |
| `NEXT_PUBLIC_API_URL`  | `http://127.0.0.1:8000` | Base da API, sem barra final                   |
| `NEXT_PUBLIC_SITE_URL` | `http://localhost:3000` | URL do próprio site, usada só em metadata/Open Graph |

## API

O backend expõe apenas JSON. A interface é uma aplicação Next.js
separada, que roda em outra porta e consome estes endpoints por HTTP —
servir HTML do FastAPI significaria manter duas interfaces vivas e duas
formas de empacotar a mesma coisa.

| Método   | Rota                             | Códigos           | Resposta                            |
| -------- | -------------------------------- | ----------------- | ----------------------------------- |
| `GET`    | `/`                              | `200`             | Identificação do serviço            |
| `GET`    | `/api/saude`                     | `200`             | Status, versão, ffmpeg, contadores  |
| `POST`   | `/api/jobs`                      | `202` `422` `429` | Id do job aceito para processamento |
| `GET`    | `/api/jobs/{id}`                 | `200` `404`       | Progresso, metadados e resultado    |
| `DELETE` | `/api/jobs/{id}`                 | `204` `404`       | Descarta o job e seus arquivos      |
| `GET`    | `/api/jobs/{id}/arquivos/{nome}` | `200` `404`       | O arquivo gerado                    |

`202`, e não `201`: o pedido foi aceito, mas o resultado ainda não
existe. `429` quando a fila passa de `VD_MAX_JOBS_EM_ANDAMENTO` —
aceitar criaria um job parado minutos em "pendente" sem explicação
visível, e a recusa honesta é melhor experiência que a promessa vaga.

### Vocabulários estáveis

Além das mensagens em português, o backend expõe códigos — para que a
interface decida o que renderizar sem casar substring de texto. Renomear
uma mensagem não pode quebrar o frontend.

| Campo          | Valores                                                                                                      |
| -------------- | ------------------------------------------------------------------------------------------------------------ |
| `formato`      | `mp4`, `mp3`, `ambos`                                                                                          |
| `status`       | `pendente`, `baixando`, `processando`, `concluido`, `erro`                                                     |
| `etapa_codigo` | `na_fila`, `consultando`, `baixando_audio`, `baixando_video`, `unindo`, `convertendo`, `concluido`, `falhou`   |
| `erro_codigo`  | `ffmpeg_ausente`, `extracao_falhou`, `sem_stream`, `ffmpeg_falhou`, `timeout`, `inesperado`                    |

O worker avança `pendente` → `baixando` → `processando` →
`concluido`/`erro`.

`pode_tentar_novamente` vem `true` para `timeout`, `ffmpeg_falhou`,
`inesperado` e `extracao_falhou`. Este último entra na lista porque na
prática quase sempre é transitório: o YouTube aplica detecção de bot
depois de vários downloads seguidos e volta a responder minutos depois.
Vídeo privado ou removido também cai em `extracao_falhou` e nunca vai
funcionar, mas a exceção não permite distinguir os dois casos — e
sugerir nova tentativa custa menos ao usuário do que declarar impossível
algo que funcionaria na segunda vez. `ffmpeg_ausente` e `sem_stream`
ficam de fora: não mudam por insistência.

Esses vocabulários são declarados duas vezes — como `StrEnum` no domínio
(`app/jobs.py`) e como `Literal` no contrato (`app/schemas.py`). A
duplicação é intencional: sem ela, um rename interno viraria breaking
change de API. `tests/test_schemas.py` compara as duas listas e falha se
divergirem.

### Decisões de segurança

Somente URLs do YouTube são aceitas, e a checagem é por host exato. A
versão anterior comparava por substring, o que aprovava
`https://evil.com/?ref=youtube.com` — e o servidor então buscava o host
do atacante, um SSRF com alcance a `127.0.0.1` e a endpoints de metadata
em nuvem.

A entrega de arquivo é subordinada ao job: o nome precisa constar em
`arquivos`, ou seja, foi produzido pelo servidor e não proposto pelo
cliente. Como segunda linha, o caminho resolvido precisa estar sob a
pasta do job.

O título do vídeo vira nome de arquivo e argumento de linha de comando
do ffmpeg, então `-` inicial é removido — `-y.mp4` seria lido como flag,
não como caminho.

## Estrutura do projeto

```
app/                        backend FastAPI
  config.py                 configuração validada na inicialização (VD_*)
  schemas.py                contratos de entrada e saída (pydantic)
  jobs.py                   domínio: Job, estados e repositório em memória
  downloader.py             pipeline: extração, download e ffmpeg
  main.py                   rotas, CORS e ciclo de vida da aplicação

tests/                      114 testes (pytest)
  test_schemas.py           validação de URL e sincronia domínio/contrato
  test_jobs.py              ciclo de vida do job e o repositório
  test_downloader.py        seleção de stream, fallback de cliente, ffmpeg
  test_api.py               rotas, códigos de status e path traversal

web/                        frontend Next.js 16 (App Router) + Tailwind v4
  app/                      layout, página única e estilos globais
  components/               formulário, cartão de job, barra de progresso
  hooks/use-download-job.ts criação do job, polling e cancelamento
  lib/api.ts                única porta de saída HTTP, com erros tipados
  lib/types.ts              espelho TypeScript do contrato da API
  lib/utils.ts              formatadores puros (tamanho, duração)

tools/
  diagnostico_clientes.py   investigação descartável: que clientes respondem hoje

downloads/                  saída em runtime, isolada por job (não versionada)
```

Nenhum componente do frontend chama `fetch` diretamente: toda
comunicação passa por `web/lib/api.ts`, que traduz status HTTP em erros
tipados (`ValidationError`, `QueueFullError`, `NotFoundError`,
`NetworkError`).

## Desenvolvimento

```bash
ruff check .
pytest
```

```bash
cd web
npm run lint
npx tsc --noEmit
npm run build
```

Não há pipeline de CI no repositório — as verificações acima são
manuais.

### Estado verificado

Aferido nesta base de código, não estimado:

- 114 testes passando; `ruff check`, `eslint` e `tsc --noEmit` sem erro.
- Teste ponta a ponta real (Big Buck Bunny 4K, formato MP4): saída em
  H.264 1920x1080 com AAC de 6 canais, 634,6 s de duração e 288.738.744
  bytes; átomos na ordem `ftyp`/`moov`/`free`/`mdat`, confirmando o
  `+faststart`; temporários limpos; entrega em `200` com
  `content-type: video/mp4`.

## Deploy

**Nada aqui está pronto para produção.** O que segue é a análise do que
seria necessário, não um guia de implantação.

### Frontend: Vercel serve bem

`web/` é um app Next.js 16 padrão, sem servidor próprio nem estado
local. Encaixa direto: aponte o projeto para o diretório `web/` e defina
`NEXT_PUBLIC_API_URL` e `NEXT_PUBLIC_SITE_URL`. A URL pública do
frontend precisa entrar em `VD_CORS_ORIGINS` no backend.

### Backend: a Vercel não serve

Análise feita contra a documentação oficial da Vercel, atualizada em
01/07/2026. São cinco impedimentos:

| # | Impedimento                                                                                        | Contornável?              |
| - | -------------------------------------------------------------------------------------------------- | ------------------------- |
| 1 | Limite de 4,5 MB no corpo da resposta — impossível entregar o arquivo de vídeo                        | Não                       |
| 2 | Repositório de jobs em memória não sobrevive a invocações serverless isoladas                         | Não                       |
| 3 | `BackgroundTasks` morre quando a resposta é enviada                                                   | Não                       |
| 4 | Filesystem efêmero e por instância: o arquivo gravado por uma invocação não existe para a seguinte    | Não                       |
| 5 | ffmpeg não está no runtime                                                                            | Sim, empacotando o binário |

Os itens 1 a 4 não têm contorno sem trocar a arquitetura — exigiriam
armazenamento de objetos com URL assinada, repositório externo de jobs e
um worker fora do ciclo da requisição. O item 5, sozinho, seria apenas
inconveniente.

### Caminho recomendado

Frontend na Vercel e backend em uma plataforma com processo persistente
e volume (Fly.io, Render, Railway), empacotado em Docker com ffmpeg na
imagem. Isso preserva a arquitetura atual sem reescrita: processo único,
jobs em memória, arquivos em disco local.

Antes de expor a qualquer rede além da local, ainda faltariam
autenticação, rate limiting por origem e uma política de retenção mais
agressiva que o TTL de uma hora.

## Limitações conhecidas

São deliberadas, dado o escopo de estudo:

- **Estado em memória.** Jobs vivem em um dicionário e somem no
  restart. Produção usaria Redis ou Postgres; a interface do repositório
  foi desenhada para que a troca fique contida em `app/jobs.py`.
- **Worker em BackgroundTasks.** Roda no mesmo processo da API. Não há
  retomada após queda, e `DELETE` descarta o job sem interromper uma
  thread já em execução: o job some da API na hora, a pasta é removida,
  e a thread termina sozinha escrevendo no vazio. Interromper de verdade
  exigiria um worker com sinal de parada cooperativo.
- **Processo único.** `--workers` quebra o polling, porque cada processo
  teria seu próprio dicionário de jobs.
- **Sem autenticação.** Qualquer um com acesso à porta cria jobs. O
  destino é uso local.
- **Sem licença definida.** O repositório não tem arquivo `LICENSE`; sem
  ele, nenhuma permissão de uso é concedida a terceiros.

## Aviso

Uso educacional. O download de conteúdo de terceiros pode violar os
Termos de Serviço do YouTube e a legislação de direitos autorais.
