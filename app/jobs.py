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
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


class StatusJob(StrEnum):
    """Estados possiveis de um job. Transicoes avancam sempre a frente."""

    PENDENTE = "pendente"
    BAIXANDO = "baixando"
    PROCESSANDO = "processando"
    CONCLUIDO = "concluido"
    ERRO = "erro"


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


@dataclass
class Job:
    """Estado completo de um download."""

    id: str
    url: str
    formato: FormatoSaida
    status: StatusJob = StatusJob.PENDENTE
    progresso: float = 0.0
    etapa: str = "Na fila"
    titulo: str | None = None
    resolucao: str | None = None
    arquivos: list[str] = field(default_factory=list)
    erro: str | None = None
    criado_em: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )

    def to_dict(self) -> dict:
        """Serializa para JSON. StrEnum vira string automaticamente."""
        return asdict(self)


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
        return job

    def obter(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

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

    def total(self) -> int:
        with self._lock:
            return len(self._jobs)


repositorio = RepositorioJobs()
