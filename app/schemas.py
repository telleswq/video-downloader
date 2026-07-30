"""Contratos da API.

Separados do dominio (app.jobs) de proposito: o modelo interno pode
evoluir sem quebrar o contrato publico, e vice-versa.

Os vocabularios de status/etapa/erro sao declarados aqui como Literal,
nao importados dos StrEnum do dominio - e isso e intencional. O preco e
duplicacao; o preco de nao pagar seria um rename interno virar breaking
change de API. `tests/test_schemas.py` compara as duas listas e falha se
divergirem, entao a duplicacao nao pode apodrecer em silencio.
"""

from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from app.jobs import FormatoSaida

# SEGURANCA: comparacao e por host exato, nunca por substring. A versao
# anterior fazia `"youtube.com" in url`, o que aprovava
# https://evil.com/?ref=youtube.com e https://youtube.com.attacker.net -
# e o servidor entao fazia uma requisicao para o host do atacante (SSRF,
# com alcance a 127.0.0.1 e a endpoints de metadata em nuvem).
HOSTS_ACEITOS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
        "www.youtu.be",
    }
)

StatusAPI = Literal[
    "pendente", "baixando", "processando", "concluido", "erro"
]
EtapaAPI = Literal[
    "na_fila",
    "consultando",
    "baixando_audio",
    "baixando_video",
    "unindo",
    "convertendo",
    "concluido",
    "falhou",
]
ErroAPI = Literal[
    "ffmpeg_ausente",
    "extracao_falhou",
    "sem_stream",
    "ffmpeg_falhou",
    "timeout",
    "inesperado",
]


class PedidoDownload(BaseModel):
    """Entrada de POST /api/jobs."""

    url: str = Field(min_length=10, max_length=2000)
    formato: FormatoSaida = FormatoSaida.MP4

    @field_validator("url")
    @classmethod
    def validar_dominio(cls, valor: str) -> str:
        limpo = valor.strip()
        partes = urlparse(limpo)

        if partes.scheme not in ("http", "https"):
            raise ValueError("A URL deve comecar com http:// ou https://")

        # .hostname ignora credenciais e porta, entao
        # https://youtube.com@evil.com resolve para "evil.com" - e cai.
        if (partes.hostname or "").lower() not in HOSTS_ACEITOS:
            raise ValueError("Apenas URLs do YouTube sao aceitas")

        return limpo


class RespostaCriacao(BaseModel):
    """Saida de POST /api/jobs."""

    id: str


class RespostaStatus(BaseModel):
    """Saida de GET /api/jobs/{id}."""

    id: str
    status: StatusAPI
    progresso: float
    etapa: str
    etapa_codigo: EtapaAPI
    formato: FormatoSaida
    titulo: str | None = None
    resolucao: str | None = None
    arquivos: list[str] = []
    erro: str | None = None
    erro_codigo: ErroAPI | None = None
    pode_tentar_novamente: bool = False
