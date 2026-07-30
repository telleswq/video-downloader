"""Configuracao central da aplicacao.

Toda constante ajustavel vive aqui. Valores podem ser sobrescritos por
variaveis de ambiente com prefixo VD_ (ex.: VD_AUDIO_BITRATE=320k) ou
por um arquivo .env na raiz - sem alterar codigo.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parent.parent


class Configuracao(BaseSettings):
    """Configuracao da aplicacao, validada na inicializacao."""

    model_config = SettingsConfigDict(
        env_prefix="VD_",
        env_file=".env",
        env_file_encoding="utf-8",
    )

    # Saida
    pasta_downloads: Path = RAIZ / "downloads"
    pasta_web: Path = RAIZ / "web"

    # Processamento
    audio_bitrate: str = "192k"
    tamanho_max_nome: int = 80

    # pytubefix: cliente usado na extracao.
    # Se o YouTube quebrar a extracao, testar "ANDROID" ou "MWEB".
    cliente_youtube: str = "WEB"

    # Timeout do ffmpeg em segundos - evita processo travado eternamente
    timeout_ffmpeg: int = 600

    def preparar(self) -> None:
        """Garante que os diretorios necessarios existem."""
        self.pasta_downloads.mkdir(parents=True, exist_ok=True)


config = Configuracao()
config.preparar()
