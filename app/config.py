"""Configuracao central da aplicacao.

Toda constante ajustavel vive aqui. Valores podem ser sobrescritos por
variaveis de ambiente com prefixo VD_ (ex.: VD_AUDIO_BITRATE=320k) ou
por um arquivo .env na raiz - sem alterar codigo.
"""

from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parent.parent

# Clientes de extracao aceitos pelo pytubefix. Lista explicita para que
# um typo em VD_CLIENTE_YOUTUBE falhe na inicializacao com mensagem
# clara, em vez de virar um "video indisponivel" enganoso em runtime.
CLIENTES_YOUTUBE = (
    "ANDROID",
    "ANDROID_CREATOR",
    "ANDROID_KIDS",
    "ANDROID_MUSIC",
    "ANDROID_PRODUCER",
    "ANDROID_TESTSUITE",
    "ANDROID_VR",
    "IOS",
    "IOS_CREATOR",
    "IOS_KIDS",
    "IOS_MUSIC",
    "MEDIA_CONNECT",
    "MWEB",
    "TV",
    "TV_EMBED",
    "WEB",
    "WEB_CREATOR",
    "WEB_EMBED",
    "WEB_KIDS",
    "WEB_MUSIC",
    "WEB_SAFARI",
)


class Configuracao(BaseSettings):
    """Configuracao da aplicacao, validada na inicializacao."""

    model_config = SettingsConfigDict(
        env_prefix="VD_",
        env_file=".env",
        env_file_encoding="utf-8",
    )

    # Saida
    pasta_downloads: Path = RAIZ / "downloads"

    # Processamento
    audio_bitrate: str = "192k"
    tamanho_max_nome: int = Field(default=80, gt=0)

    # TRADE-OFF EXPLICITO: compatibilidade x resolucao.
    #
    # O YouTube vem entregando as resolucoes mais altas apenas em AV1.
    # AV1 toca em navegadores atuais e no VLC, mas nao no QuickTime, em
    # players de hardware antigos nem em boa parte das TVs - o arquivo
    # baixa certo e nao abre, que e o pior resultado possivel para quem
    # so queria um mp4.
    #
    # Com True, escolhemos a maior resolucao em H.264 (avc1), que toca
    # em qualquer lugar - hoje isso costuma significar 720p. Com False,
    # vale a maior resolucao disponivel, aceitando AV1. Reencodar AV1
    # para H.264 nao e alternativa: custaria minutos de CPU por video e
    # degradaria a imagem.
    preferir_h264: bool = True

    # pytubefix: clientes tentados na extracao, em ordem.
    #
    # Nao e preferencia estetica - e a unica defesa pratica contra a
    # fragilidade da extracao. O YouTube passou a exigir PoToken no
    # cliente WEB e as streams de alta resolucao falham no meio do
    # download com SABRError, mesmo tendo sido listadas normalmente. A
    # falha so aparece ao baixar, entao nao ha como escolher o cliente
    # certo antecipadamente: e preciso tentar e cair para o proximo.
    #
    # ANDROID_VR vem primeiro por ser o que hoje entrega 1080p+ sem
    # PoToken. Os demais ficam como rede de seguranca para quando o
    # YouTube mudar de novo - e ele muda.
    clientes_youtube: tuple[str, ...] = ("ANDROID_VR", "WEB", "TV", "MWEB")

    # Timeout do ffmpeg em segundos - evita processo travado eternamente
    timeout_ffmpeg: int = Field(default=600, gt=0)

    # Timeout de cada requisicao HTTP do download. Sem isso o pytubefix
    # usa urlopen sem timeout: uma conexao travada seguraria a thread
    # para sempre, e o pool do Starlette tem apenas 40.
    timeout_download: int = Field(default=60, gt=0)
    tentativas_download: int = Field(default=2, ge=0)

    # Teto de downloads simultaneos. Sem ele, N requisicoes viram N
    # downloads competindo por banda, CPU de ffmpeg e disco - e saturam
    # o mesmo threadpool que atende o polling de status.
    max_downloads_simultaneos: int = Field(default=3, gt=0)

    # Ciclo de vida dos jobs em memoria. Sem TTL o dicionario e a pasta
    # de downloads crescem para sempre.
    ttl_jobs_segundos: int = Field(default=3600, gt=0)
    max_jobs: int = Field(default=500, gt=0)

    # Teto da fila. Passando disso a API responde 429 em vez de aceitar
    # trabalho que nao tem como executar em tempo util.
    max_jobs_em_andamento: int = Field(default=20, gt=0)

    # Origens liberadas para o frontend Next.js, que roda em outra porta
    # e portanto e cross-origin. Lista explicita, nunca "*": com "*" o
    # navegador de qualquer site poderia disparar downloads nesta API.
    cors_origins: tuple[str, ...] = (
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    )

    @field_validator("pasta_downloads")
    @classmethod
    def resolver_caminho(cls, valor: Path) -> Path:
        """Converte para caminho absoluto.

        SEGURANCA: um caminho relativo faz o pathlib produzir nomes sem
        prefixo - Path(".") / "-y.mp4" e a string "-y.mp4", que o ffmpeg
        leria como flag. Resolver garante que todo caminho comece com "/".
        """
        return valor.expanduser().resolve()

    @field_validator("clientes_youtube")
    @classmethod
    def validar_clientes(cls, valor: tuple[str, ...]) -> tuple[str, ...]:
        if not valor:
            raise ValueError("Informe ao menos um cliente do YouTube.")

        desconhecidos = [c for c in valor if c not in CLIENTES_YOUTUBE]
        if desconhecidos:
            aceitos = ", ".join(CLIENTES_YOUTUBE)
            raise ValueError(
                f"Cliente(s) invalido(s): {', '.join(desconhecidos)}. "
                f"Aceitos: {aceitos}"
            )
        return valor

    def preparar(self) -> None:
        """Garante que os diretorios necessarios existem."""
        self.pasta_downloads.mkdir(parents=True, exist_ok=True)


config = Configuracao()
