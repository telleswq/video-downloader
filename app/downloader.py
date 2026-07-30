"""Download via pytubefix e pos-processamento via ffmpeg.

CONCEITO CENTRAL - por que ffmpeg e obrigatorio:

    O YouTube entrega dois tipos de stream.

    progressive : video + audio no mesmo arquivo, MAS limitado a 720p
    adaptive    : video E audio em arquivos SEPARADOS, ate 4K+

    Para obter a maior resolucao e obrigatorio baixar duas streams
    adaptive e uni-las com ffmpeg. Downloaders ingenuos usam progressive,
    entregam 720p e acham que entregaram "maxima qualidade".

    O merge usa "-c:v copy": copia o fluxo de video sem reencodar.
    E quase instantaneo e nao perde qualidade. Reencodar aqui seria
    desperdicio de CPU e degradacao gratuita.
"""

import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from pytubefix import YouTube

from app.config import config
from app.jobs import FormatoSaida, StatusJob, repositorio

CARACTERES_INVALIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
ESPACOS_REPETIDOS = re.compile(r"\s+")


class ErroDownload(RuntimeError):
    """Falha esperada e legivel para o usuario final."""


class ErroExtracao(ErroDownload):
    """Falha ao consultar o video no YouTube.

    Causas tipicas: video removido, privado, com restricao regional, ou
    o proprio cliente do pytubefix quebrado por mudanca da plataforma.
    """


def sanitizar_nome(nome: str) -> str:
    """Converte um titulo em nome de arquivo seguro.

    Remove caracteres invalidos em sistemas de arquivos, colapsa espacos
    e trunca. Retorna "video" se nada sobrar.
    """
    limpo = CARACTERES_INVALIDOS.sub("", nome)
    limpo = ESPACOS_REPETIDOS.sub(" ", limpo).strip(" .")
    return limpo[: config.tamanho_max_nome].strip() or "video"


def rodar_ffmpeg(argumentos: list[str]) -> None:
    """Executa ffmpeg com timeout e erro legivel.

    O timeout existe porque um ffmpeg travado seguraria o worker para
    sempre - o job nunca sairia de "processando".
    """
    try:
        processo = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-nostdin", *argumentos],
            capture_output=True,
            text=True,
            timeout=config.timeout_ffmpeg,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ErroDownload(
            f"ffmpeg excedeu {config.timeout_ffmpeg}s e foi interrompido."
        ) from exc
    except FileNotFoundError as exc:
        raise ErroDownload("ffmpeg nao encontrado no PATH.") from exc

    if processo.returncode != 0:
        detalhe = (processo.stderr or "").strip()[:300]
        raise ErroDownload(f"ffmpeg falhou: {detalhe or 'erro desconhecido'}")


def _callback_progresso(job_id: str) -> Callable:
    """Cria o callback que o pytubefix chama a cada chunk baixado.

    O progresso para em 90% - os 10% restantes representam o merge e a
    conversao, que nao tem progresso granular disponivel.
    """

    def ao_progredir(stream, chunk, bytes_restantes: int) -> None:
        total = stream.filesize or 1
        baixado = total - bytes_restantes
        repositorio.atualizar(
            job_id, progresso=round(baixado / total * 90, 1)
        )

    return ao_progredir


def _melhor_video(yt: YouTube):
    """Maior resolucao disponivel em stream adaptive de video."""
    return (
        yt.streams.filter(
            adaptive=True, only_video=True, file_extension="mp4"
        )
        .order_by("resolution")
        .desc()
        .first()
    )


def _melhor_audio(yt: YouTube):
    """Maior bitrate disponivel em stream de audio."""
    return yt.streams.filter(only_audio=True).order_by("abr").desc().first()


def processar(job_id: str, url: str, formato: FormatoSaida) -> None:
    """Executa o download completo. Roda em background.

    Nunca propaga excecao: qualquer falha vira status ERRO no job, para
    o frontend exibir. Um worker que levanta excecao mata o job em
    silencio e o usuario fica olhando uma barra parada.
    """
    temporarios: list[Path] = []

    try:
        if not shutil.which("ffmpeg"):
            raise ErroDownload("ffmpeg nao encontrado no PATH.")

        repositorio.atualizar(
            job_id, status=StatusJob.BAIXANDO, etapa="Consultando video"
        )

        try:
            yt = YouTube(
                url,
                client=config.cliente_youtube,
                on_progress_callback=_callback_progresso(job_id),
            )
            titulo_original = yt.title
        except Exception as exc:
            raise ErroExtracao(
                f"Nao foi possivel acessar o video "
                f"({type(exc).__name__}). Ele pode estar indisponivel, "
                f"privado ou com restricao regional."
            ) from exc
        titulo = sanitizar_nome(titulo_original)
        repositorio.atualizar(job_id, titulo=titulo_original)

        stream_audio = _melhor_audio(yt)
        if stream_audio is None:
            raise ErroDownload("Nenhuma stream de audio disponivel.")

        stream_video = _melhor_video(yt) if formato.inclui_video else None
        if formato.inclui_video and stream_video is None:
            raise ErroDownload("Nenhuma stream de video disponivel.")

        if stream_video is not None:
            repositorio.atualizar(job_id, resolucao=stream_video.resolution)

        # --- download das streams -----------------------------------
        repositorio.atualizar(job_id, etapa="Baixando audio")
        caminho_audio = Path(
            stream_audio.download(
                output_path=str(config.pasta_downloads),
                filename=f"{titulo}__audio.m4a",
            )
        )
        temporarios.append(caminho_audio)

        caminho_video = None
        if stream_video is not None:
            repositorio.atualizar(
                job_id, etapa=f"Baixando video {stream_video.resolution}"
            )
            caminho_video = Path(
                stream_video.download(
                    output_path=str(config.pasta_downloads),
                    filename=f"{titulo}__video.mp4",
                )
            )
            temporarios.append(caminho_video)

        # --- pos-processamento --------------------------------------
        repositorio.atualizar(
            job_id, status=StatusJob.PROCESSANDO, progresso=92.0
        )
        gerados: list[str] = []

        if caminho_video is not None:
            repositorio.atualizar(job_id, etapa="Unindo video e audio")
            saida_mp4 = config.pasta_downloads / f"{titulo}.mp4"
            rodar_ffmpeg(
                [
                    "-i", str(caminho_video),
                    "-i", str(caminho_audio),
                    "-c:v", "copy",
                    "-c:a", "aac",
                    "-b:a", config.audio_bitrate,
                    "-movflags", "+faststart",
                    "-y", str(saida_mp4),
                ]
            )
            gerados.append(saida_mp4.name)

        if formato.inclui_audio:
            repositorio.atualizar(
                job_id, etapa="Convertendo para MP3", progresso=96.0
            )
            saida_mp3 = config.pasta_downloads / f"{titulo}.mp3"
            rodar_ffmpeg(
                [
                    "-i", str(caminho_audio),
                    "-vn",
                    "-acodec", "libmp3lame",
                    "-b:a", config.audio_bitrate,
                    "-y", str(saida_mp3),
                ]
            )
            gerados.append(saida_mp3.name)

        repositorio.atualizar(
            job_id,
            status=StatusJob.CONCLUIDO,
            progresso=100.0,
            etapa="Concluido",
            arquivos=gerados,
        )

    except ErroDownload as exc:
        repositorio.atualizar(
            job_id, status=StatusJob.ERRO, etapa="Falhou", erro=str(exc)
        )
    except Exception as exc:
        repositorio.atualizar(
            job_id,
            status=StatusJob.ERRO,
            etapa="Falhou",
            erro=f"Erro inesperado: {type(exc).__name__}: {exc}",
        )
    finally:
        for caminho in temporarios:
            caminho.unlink(missing_ok=True)
