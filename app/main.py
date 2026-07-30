"""Aplicacao FastAPI.

Endpoints:
    GET  /                              interface web
    GET  /api/saude                     healthcheck
    POST /api/jobs                      cria um download
    GET  /api/jobs/{id}                 consulta progresso
    GET  /api/jobs/{id}/arquivos/{nome} baixa o resultado
"""

from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.config import config
from app.downloader import limpar_expirados, processar
from app.jobs import Job, repositorio
from app.schemas import PedidoDownload, RespostaCriacao, RespostaStatus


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
    version="0.1.0",
    description="Projeto de estudo - pytubefix + ffmpeg + FastAPI",
    lifespan=ciclo_de_vida,
)

# CSS e JS da interface. Sem este mount, qualquer <link> ou <script src>
# de web/ responderia 404 - a rota "/" serve apenas o HTML.
# check_dir=False para que a aplicacao suba antes de web/ existir.
app.mount(
    "/estatico",
    StaticFiles(directory=config.pasta_web, check_dir=False),
    name="estatico",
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
        resolucao=job.resolucao,
        arquivos=job.arquivos,
        erro=job.erro,
        erro_codigo=job.erro_codigo,
        pode_tentar_novamente=job.pode_tentar_novamente,
    )


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def interface() -> str:
    """Serve a interface."""
    arquivo = config.pasta_web / "index.html"
    if not arquivo.is_file():
        return (
            "<h1>Video Downloader</h1>"
            "<p>Interface ainda nao construida. "
            'Veja a API em <a href="/docs">/docs</a>.</p>'
        )
    return arquivo.read_text(encoding="utf-8")


@app.get("/api/saude")
async def saude() -> dict[str, object]:
    """Healthcheck com contagem de jobs na memoria.

    async de proposito: rotas declaradas com `def` rodam no threadpool
    do Starlette - o mesmo que executa os downloads. Sob carga, o
    polling ficaria na fila atras deles e a API pareceria morta.
    """
    return {"status": "ok", "jobs_em_memoria": repositorio.total()}


@app.post("/api/jobs", response_model=RespostaCriacao, status_code=202)
def criar_job(
    pedido: PedidoDownload, tarefas: BackgroundTasks
) -> RespostaCriacao:
    """Cria um job e retorna imediatamente.

    202 Accepted, nao 201: o recurso foi aceito para processamento, mas
    ainda nao existe como resultado. O cliente consulta o progresso.
    """
    limpar_expirados()
    job = repositorio.criar(pedido.url, pedido.formato)
    tarefas.add_task(processar, job.id, pedido.url, pedido.formato)
    return RespostaCriacao(id=job.id)


@app.get("/api/jobs/{job_id}", response_model=RespostaStatus)
async def status_job(job_id: str) -> RespostaStatus:
    """Consulta o estado de um job."""
    job = repositorio.obter(job_id)
    if job is None:
        raise HTTPException(404, "Job nao encontrado")
    return para_resposta(job)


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
    if job is None or nome not in job.arquivos:
        raise HTTPException(404, "Arquivo nao encontrado")

    base = (config.pasta_downloads / job_id).resolve()
    caminho = (base / nome).resolve()

    if base not in caminho.parents or not caminho.is_file():
        raise HTTPException(404, "Arquivo nao encontrado")

    return FileResponse(caminho, filename=caminho.name)
