"""Contratos da API.

Separados do dominio (app.jobs) de proposito: o modelo interno pode
evoluir sem quebrar o contrato publico, e vice-versa.
"""

from pydantic import BaseModel, Field, field_validator

from app.jobs import FormatoSaida

DOMINIOS_ACEITOS = ("youtube.com", "youtu.be")


class PedidoDownload(BaseModel):
    """Entrada de POST /api/jobs."""

    url: str = Field(min_length=10, max_length=2000)
    formato: FormatoSaida = FormatoSaida.MP4

    @field_validator("url")
    @classmethod
    def validar_dominio(cls, valor: str) -> str:
        limpo = valor.strip()
        if not limpo.startswith(("http://", "https://")):
            raise ValueError("A URL deve comecar com http:// ou https://")
        if not any(d in limpo for d in DOMINIOS_ACEITOS):
            raise ValueError("Apenas URLs do YouTube sao aceitas")
        return limpo


class RespostaCriacao(BaseModel):
    """Saida de POST /api/jobs."""

    id: str


class RespostaStatus(BaseModel):
    """Saida de GET /api/jobs/{id}."""

    id: str
    status: str
    progresso: float
    etapa: str
    titulo: str | None = None
    resolucao: str | None = None
    arquivos: list[str] = []
    erro: str | None = None
