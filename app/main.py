"""Aplicacao FastAPI.

Endpoints:
    GET    /                              identificacao do servico
    GET    /api/saude                     healthcheck
    POST   /api/jobs                      cria um download
    GET    /api/jobs/{id}                 consulta progresso
    DELETE /api/jobs/{id}                 cancela e descarta o job
    GET    /api/jobs/{id}/arquivos/{nome} baixa o resultado
"""

import shutil
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.config import config
from app.downloader import limpar_expirados, processar
from app.jobs import Job, repositorio
from app.schemas import (
    ArquivoAPI,
    PedidoDownload,
    RespostaCriacao,
    RespostaSaude,
    RespostaStatus,
)

VERSAO = "0.2.0"


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    """Prepara o ambiente na subida.

    Criar diretorio durante o import do modulo era efeito colateral
    invisivel: qualquer import de app.config mexia no disco, inclusive
    na coleta de testes.
    """
    config.preparar()
    yield


app = FastAPI(
    title="Video Downloader",
    version=VERSAO,
    description="Projeto de estudo - pytubefix + ffmpeg + FastAPI",
    lifespan=ciclo_de_vida,
)

# O frontend Next.js roda em outra porta, entao toda chamada e
# cross-origin. A lista e explicita e allow_credentials fica desligado:
# a API nao usa cookie de sessao, e "*" permitiria que qualquer site
# aberto no navegador do usuario disparasse downloads nesta maquina.
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(config.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)


def para_resposta(job: Job) -> RespostaStatus:
    """Mapeia o dominio para o contrato publico.

    Explicito de proposito: `RespostaStatus(**job.to_dict())` funcionava
    apenas porque o Pydantic descarta campos extras em silencio. Um
    campo novo no Job (url, por exemplo) ficava fora da resposta por
    sorte, nao por decisao.
    """
    return RespostaStatus(
        id=job.id,
        status=job.status,
        progresso=job.progresso,
        etapa=job.etapa,
        etapa_codigo=job.etapa_codigo,
        formato=job.formato,
        titulo=job.titulo,
        autor=job.autor,
        duracao_segundos=job.duracao_segundos,
        thumbnail=job.thumbnail,
        resolucao=job.resolucao,
        arquivos=[
            ArquivoAPI(
                nome=arquivo.nome,
                formato=arquivo.formato,
                tamanho_bytes=arquivo.tamanho_bytes,
                url=f"/api/jobs/{job.id}/arquivos/{quote(arquivo.nome)}",
            )
            for arquivo in job.arquivos
        ],
        erro=job.erro,
        erro_codigo=job.erro_codigo,
        pode_tentar_novamente=job.pode_tentar_novamente,
        criado_em=job.criado_em,
    )


@app.exception_handler(RequestValidationError)
async def tratar_erro_de_validacao(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Limpa as mensagens de validacao antes de devolve-las.

    O Pydantic prefixa erros vindos de ValueError com "Value error, ".
    Esse prefixo e detalhe de implementacao da biblioteca e chegava
    literalmente na tela do usuario: "Value error, Apenas URLs do
    YouTube sao aceitas". A alternativa seria cada cliente aprender a
    remover o prefixo - regra de apresentacao replicada em todo
    consumidor da API, que quebra silenciosamente se o Pydantic mudar
    o texto. O formato da resposta permanece o do FastAPI.
    """
    erros = []
    for erro in exc.errors():
        limpo = dict(erro)
        limpo["msg"] = str(erro.get("msg", "")).removeprefix("Value error, ")
        # ctx pode conter a excecao original, que nao e serializavel.
        limpo.pop("ctx", None)
        erros.append(limpo)

    return JSONResponse(status_code=422, content={"detail": erros})


@app.get("/", include_in_schema=False)
async def raiz() -> dict[str, str]:
    """Identifica o servico.

    Esta aplicacao e uma API, nao um servidor de paginas: a interface e
    um app Next.js proprio, que roda em outra porta e consome estes
    endpoints por HTTP. Servir HTML daqui significaria manter duas
    interfaces vivas e duas formas de empacotar a mesma coisa.
    """
    return {
        "servico": "Video Downloader API",
        "versao": VERSAO,
        "documentacao": "/docs",
    }


@app.get("/api/saude", response_model=RespostaSaude)
async def saude() -> RespostaSaude:
    """Healthcheck.

    Reporta a presenca do ffmpeg porque sem ele nenhum download conclui:
    e melhor o frontend avisar na abertura do que deixar cada job falhar
    individualmente depois de baixar as streams.

    async de proposito: rotas declaradas com `def` rodam no threadpool
    do Starlette - o mesmo que executa os downloads. Sob carga, o
    polling ficaria na fila atras deles e a API pareceria morta.
    """
    tem_ffmpeg = shutil.which("ffmpeg") is not None
    return RespostaSaude(
        status="ok" if tem_ffmpeg else "degradado",
        versao=VERSAO,
        ffmpeg=tem_ffmpeg,
        jobs_ativos=repositorio.em_andamento(),
        jobs_em_memoria=repositorio.total(),
    )


@app.post("/api/jobs", response_model=RespostaCriacao, status_code=202)
def criar_job(
    pedido: PedidoDownload, tarefas: BackgroundTasks
) -> RespostaCriacao:
    """Cria um job e retorna imediatamente.

    202 Accepted, nao 201: o recurso foi aceito para processamento, mas
    ainda nao existe como resultado. O cliente consulta o progresso.

    429 quando a fila esta cheia. Aceitar o pedido criaria um job que
    ficaria minutos parado em "pendente" sem explicacao visivel - a
    recusa honesta e melhor experiencia que a promessa vaga.
    """
    limpar_expirados()

    if repositorio.em_andamento() >= config.max_jobs_em_andamento:
        raise HTTPException(
            429, "Fila cheia. Tente novamente em alguns instantes."
        )

    job = repositorio.criar(pedido.url, pedido.formato)
    tarefas.add_task(processar, job.id, pedido.url, pedido.formato)
    return RespostaCriacao(
        id=job.id, status=job.status, criado_em=job.criado_em
    )


@app.get("/api/jobs/{job_id}", response_model=RespostaStatus)
async def status_job(job_id: str) -> RespostaStatus:
    """Consulta o estado de um job."""
    job = repositorio.obter(job_id)
    if job is None:
        raise HTTPException(404, "Job não encontrado")
    return para_resposta(job)


@app.delete("/api/jobs/{job_id}", status_code=204)
async def cancelar_job(job_id: str) -> Response:
    """Descarta um job e seus arquivos.

    LIMITACAO HONESTA: isto nao interrompe um download em andamento. O
    worker roda em BackgroundTasks, que nao expoe cancelamento, e uma
    thread em Python nao pode ser morta de fora com seguranca. O job
    some da API na hora e a pasta e removida no fim; a thread termina
    sozinha e sua escrita cai no vazio, porque `atualizar` ignora job
    inexistente. Interromper de verdade exige um worker com sinal de
    parada cooperativo - passo natural quando houver fila externa.
    """
    if not repositorio.remover(job_id):
        raise HTTPException(404, "Job não encontrado")

    shutil.rmtree(config.pasta_downloads / job_id, ignore_errors=True)
    return Response(status_code=204)


@app.get("/api/jobs/{job_id}/arquivos/{nome}")
async def baixar_arquivo(job_id: str, nome: str) -> FileResponse:
    """Entrega um arquivo gerado por um job.

    SEGURANCA: a entrega e subordinada ao job. O endpoint global
    anterior (/api/arquivos/{nome}) deixava baixar o resultado de
    qualquer pessoa bastando adivinhar o titulo do video, que e o nome
    do arquivo. Aqui o nome precisa constar em job.arquivos - ou seja,
    foi produzido pelo servidor, nao proposto pelo cliente.

    A verificacao de containment permanece como segunda linha: mesmo
    com o nome validado, resolvemos o caminho e exigimos que ele esteja
    sob a pasta do job.
    """
    job = repositorio.obter(job_id)
    if job is None or nome not in {a.nome for a in job.arquivos}:
        raise HTTPException(404, "Arquivo não encontrado")

    base = (config.pasta_downloads / job_id).resolve()
    caminho = (base / nome).resolve()

    if base not in caminho.parents or not caminho.is_file():
        raise HTTPException(404, "Arquivo não encontrado")

    return FileResponse(caminho, filename=caminho.name)
