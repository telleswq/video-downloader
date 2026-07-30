"""Dominio de jobs de download.

Um job representa um download em andamento. O cliente cria o job,
recebe um ID e consulta o progresso por polling.

LIMITACAO CONHECIDA (didatica):
    O armazenamento e um dicionario em memoria. Isso so funciona com um
    unico processo (uvicorn sem --workers). Com multiplos workers cada
    processo teria seu proprio dicionario, e o polling encontraria jobs
    "inexistentes" de forma aleatoria.

    Em producao o repositorio seria Redis ou PostgreSQL. A interface
    abaixo (criar/obter/atualizar) foi desenhada para que essa troca
    afete apenas este arquivo.
"""

import threading
import uuid
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum


class StatusJob(StrEnum):
    """Estados possiveis de um job.

    Por convencao o worker so avanca (PENDENTE -> BAIXANDO ->
    PROCESSANDO -> CONCLUIDO/ERRO). A convencao NAO e imposta por
    codigo: `atualizar` aceita qualquer status. Manter a regra e
    responsabilidade de quem escreve, e hoje o unico escritor e
    `downloader.processar`.
    """

    PENDENTE = "pendente"
    BAIXANDO = "baixando"
    PROCESSANDO = "processando"
    CONCLUIDO = "concluido"
    ERRO = "erro"


class EtapaJob(StrEnum):
    """Etapa atual, em codigo estavel para o cliente.

    Existe separada de `Job.etapa` (texto humano) porque o frontend
    precisa decidir o que renderizar sem casar substring de portugues.
    Renomear a mensagem nao pode quebrar a interface.
    """

    NA_FILA = "na_fila"
    CONSULTANDO = "consultando"
    BAIXANDO_AUDIO = "baixando_audio"
    BAIXANDO_VIDEO = "baixando_video"
    UNINDO = "unindo"
    CONVERTENDO = "convertendo"
    CONCLUIDO = "concluido"
    FALHOU = "falhou"


class ErroCodigo(StrEnum):
    """Causa da falha, em codigo estavel para o cliente."""

    FFMPEG_AUSENTE = "ffmpeg_ausente"
    EXTRACAO_FALHOU = "extracao_falhou"
    SEM_STREAM = "sem_stream"
    FFMPEG_FALHOU = "ffmpeg_falhou"
    TIMEOUT = "timeout"
    INESPERADO = "inesperado"


# Falhas em que repetir o mesmo pedido pode dar outro resultado - o
# frontend usa isso para decidir se mostra "tentar de novo".
#
# EXTRACAO_FALHOU entra na lista porque, na pratica, quase sempre e
# transitoria: o YouTube aplica deteccao de bot depois de varios
# downloads seguidos e volta a responder minutos depois, e o SABR falha
# de forma intermitente. Video privado ou removido tambem cai aqui e
# nunca vai funcionar, mas nao ha como distinguir os dois casos pela
# excecao - e sugerir uma nova tentativa custa menos ao usuario do que
# declarar impossivel algo que ia funcionar na segunda vez.
#
# FFMPEG_AUSENTE e SEM_STREAM ficam de fora: nao mudam por insistencia.
ERROS_RETENTAVEIS = frozenset(
    {
        ErroCodigo.TIMEOUT,
        ErroCodigo.FFMPEG_FALHOU,
        ErroCodigo.INESPERADO,
        ErroCodigo.EXTRACAO_FALHOU,
    }
)


class FormatoSaida(StrEnum):
    """Formatos que o usuario pode solicitar."""

    MP4 = "mp4"
    MP3 = "mp3"
    AMBOS = "ambos"

    @property
    def inclui_video(self) -> bool:
        return self in (FormatoSaida.MP4, FormatoSaida.AMBOS)

    @property
    def inclui_audio(self) -> bool:
        return self in (FormatoSaida.MP3, FormatoSaida.AMBOS)


@dataclass(frozen=True)
class ArquivoGerado:
    """Um arquivo pronto para entrega.

    Imutavel: uma vez que o ffmpeg terminou, nome e tamanho nao mudam
    mais. Guardar o tamanho aqui evita um stat() no disco a cada
    polling - o frontend precisa do numero para exibir "12,4 MB".
    """

    nome: str
    formato: FormatoSaida
    tamanho_bytes: int


@dataclass
class Job:
    """Estado completo de um download."""

    id: str
    url: str
    formato: FormatoSaida
    status: StatusJob = StatusJob.PENDENTE
    progresso: float = 0.0
    etapa: str = "Na fila"
    etapa_codigo: EtapaJob = EtapaJob.NA_FILA
    titulo: str | None = None
    autor: str | None = None
    duracao_segundos: int | None = None
    thumbnail: str | None = None
    resolucao: str | None = None
    arquivos: list[ArquivoGerado] = field(default_factory=list)
    erro: str | None = None
    erro_codigo: ErroCodigo | None = None
    criado_em: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )

    @property
    def em_andamento(self) -> bool:
        """Se o job ainda ocupa (ou vai ocupar) um worker."""
        return self.status in (
            StatusJob.PENDENTE,
            StatusJob.BAIXANDO,
            StatusJob.PROCESSANDO,
        )

    @property
    def pode_tentar_novamente(self) -> bool:
        """Se repetir o pedido tem chance de mudar o resultado."""
        return self.erro_codigo in ERROS_RETENTAVEIS

    def to_dict(self) -> dict[str, object]:
        """Serializa para JSON.

        `asdict` devolve os membros de StrEnum, que sao instancias de
        `str` - o encoder JSON os aceita sem conversao. A propriedade
        `pode_tentar_novamente` nao e campo do dataclass, entao entra
        explicitamente.
        """
        dados = asdict(self)
        dados["pode_tentar_novamente"] = self.pode_tentar_novamente
        return dados


class RepositorioJobs:
    """Armazenamento thread-safe de jobs em memoria.

    O lock e necessario porque o worker de background escreve enquanto
    a requisicao de polling le.
    """

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def criar(self, url: str, formato: FormatoSaida) -> Job:
        job = Job(id=uuid.uuid4().hex[:8], url=url, formato=formato)
        with self._lock:
            self._jobs[job.id] = job
        return replace(job)

    def obter(self, job_id: str) -> Job | None:
        """Devolve um SNAPSHOT do job, nunca a instancia viva.

        Devolver a referencia deixaria a leitura fora do lock: o worker
        escreve status, progresso e arquivos em setattr sequenciais, e o
        polling poderia interceptar no meio - retornando, por exemplo,
        status "concluido" com arquivos vazios. A copia e tirada sob o
        lock, entao todos os campos vem do mesmo instante.
        """
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            return replace(job, arquivos=list(job.arquivos))

    def atualizar(self, job_id: str, **campos) -> None:
        """Atualiza campos de um job existente.

        Levanta AttributeError se um campo inexistente for passado -
        falha alto em vez de silenciosamente criar atributo novo.
        """
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            for chave, valor in campos.items():
                if not hasattr(job, chave):
                    raise AttributeError(f"Job nao possui o campo '{chave}'")
                setattr(job, chave, valor)

    def remover(self, job_id: str) -> bool:
        with self._lock:
            return self._jobs.pop(job_id, None) is not None

    def expirar(self, ttl_segundos: int, maximo: int) -> list[str]:
        """Remove jobs velhos demais ou excedentes e devolve os IDs.

        Sem isso o dicionario cresce de forma monotonica: nada nunca
        removia um job. Devolve os IDs para que o chamador possa apagar
        os arquivos correspondentes - o repositorio nao conhece disco.
        """
        agora = datetime.now(UTC)
        with self._lock:
            def idade(job: Job) -> float:
                return (
                    agora - datetime.fromisoformat(job.criado_em)
                ).total_seconds()

            expirados = [
                job_id
                for job_id, job in self._jobs.items()
                if idade(job) > ttl_segundos
            ]

            for job_id in expirados:
                del self._jobs[job_id]

            # Teto duro: mesmo dentro do TTL, nao guardamos mais que o
            # maximo. Descarta os mais antigos primeiro.
            if len(self._jobs) > maximo:
                por_idade = sorted(
                    self._jobs.items(), key=lambda par: par[1].criado_em
                )
                excedentes = por_idade[: len(self._jobs) - maximo]
                for job_id, _ in excedentes:
                    del self._jobs[job_id]
                    expirados.append(job_id)

        return expirados

    def limpar(self) -> None:
        """Esvazia o repositorio. Existe para isolamento de testes."""
        with self._lock:
            self._jobs.clear()

    def total(self) -> int:
        with self._lock:
            return len(self._jobs)

    def em_andamento(self) -> int:
        """Quantos jobs ainda nao terminaram.

        Usado para recusar trabalho novo (429) quando a fila ja passou
        do teto - aceitar o pedido criaria um job que ficaria minutos em
        "pendente" sem que o usuario entendesse o porque.
        """
        with self._lock:
            return sum(1 for job in self._jobs.values() if job.em_andamento)


repositorio = RepositorioJobs()
