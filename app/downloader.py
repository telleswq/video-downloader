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
    desperdicio de CPU e degradacao gratuita. O audio segue a mesma
    regra quando ja vem em mp4/AAC ("-c:a copy"); so quando o YouTube
    entrega Opus em WebM e que reencodar e inevitavel, porque o
    container mp4 nao o carrega de forma amplamente compativel.

ISOLAMENTO POR JOB:
    Cada job trabalha em downloads/{job_id}/. Derivar nomes apenas do
    titulo fazia dois jobs do mesmo video colidirem: o `finally` de um
    apagava o temporario que o ffmpeg do outro ainda lia, o "-y"
    sobrescrevia a saida alheia, e o skip_existing=True (default do
    pytubefix) podia "concluir" um download sem baixar nada, reusando o
    arquivo remanescente de outro job.
"""

import logging
import re
import shutil
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pytubefix import YouTube

from app.config import config
from app.jobs import (
    ArquivoGerado,
    ErroCodigo,
    EtapaJob,
    FormatoSaida,
    StatusJob,
    repositorio,
)

logger = logging.getLogger(__name__)

CARACTERES_INVALIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
ESPACOS_REPETIDOS = re.compile(r"\s+")

# Teto de downloads simultaneos. Sem ele, N requisicoes viram N
# downloads competindo por banda, CPU e disco - e ocupam o mesmo
# threadpool do Starlette (40 threads) que atende as demais rotas.
_semaforo = threading.BoundedSemaphore(config.max_downloads_simultaneos)


class ErroDownload(RuntimeError):
    """Falha esperada e legivel para o usuario final."""

    codigo_padrao = ErroCodigo.INESPERADO

    def __init__(
        self, mensagem: str, codigo: ErroCodigo | None = None
    ) -> None:
        super().__init__(mensagem)
        self.codigo = codigo or self.codigo_padrao


class ErroExtracao(ErroDownload):
    """Falha ao consultar o video no YouTube.

    Causas tipicas: video removido, privado, com restricao regional, ou
    o proprio cliente do pytubefix quebrado por mudanca da plataforma.
    """

    codigo_padrao = ErroCodigo.EXTRACAO_FALHOU


def sanitizar_nome(nome: str) -> str:
    """Converte um titulo em nome de arquivo seguro.

    Remove caracteres invalidos em sistemas de arquivos, colapsa espacos
    e trunca. Retorna "video" se nada sobrar.

    SEGURANCA: o "-" inicial e removido. O titulo vem do YouTube e vira
    argumento de linha de comando do ffmpeg; um nome como "-y.mp4" seria
    lido como flag, nao como caminho.
    """
    limpo = CARACTERES_INVALIDOS.sub("", nome)
    limpo = ESPACOS_REPETIDOS.sub(" ", limpo).strip(" .")
    limpo = limpo[: config.tamanho_max_nome].strip()
    return limpo.lstrip("-").strip() or "video"


def rodar_ffmpeg(argumentos: list[str]) -> None:
    """Executa ffmpeg com timeout e erro legivel.

    O timeout existe porque um ffmpeg travado seguraria o worker para
    sempre - o job nunca sairia de "processando".

    O stderr completo vai para o log, nao para a resposta HTTP: ele
    contem caminhos absolutos do filesystem do servidor.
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
            f"O processamento excedeu {config.timeout_ffmpeg}s e foi "
            f"interrompido.",
            ErroCodigo.TIMEOUT,
        ) from exc
    except FileNotFoundError as exc:
        raise ErroDownload(
            "ffmpeg não encontrado no PATH.", ErroCodigo.FFMPEG_AUSENTE
        ) from exc

    if processo.returncode != 0:
        logger.error(
            "ffmpeg falhou (codigo %s): %s",
            processo.returncode,
            (processo.stderr or "").strip(),
        )
        raise ErroDownload(
            "Falha ao processar o arquivo de mídia.",
            ErroCodigo.FFMPEG_FALHOU,
        )


class FaixaProgresso:
    """Intervalo de progresso que a fase corrente ocupa.

    O pytubefix aceita UM callback por objeto YouTube, e ele e chamado
    para todas as streams. Sem mapear cada fase para uma faixa, o audio
    ia de 0 a 90% e o video recomecava do zero - a barra andava para
    tras na cara do usuario.
    """

    def __init__(self) -> None:
        self.inicio = 0.0
        self.fim = 90.0

    def definir(self, inicio: float, fim: float) -> None:
        self.inicio = inicio
        self.fim = fim


def _callback_progresso(job_id: str, faixa: FaixaProgresso) -> Callable:
    """Cria o callback que o pytubefix chama a cada chunk baixado.

    O progresso para em 90% - os 10% restantes representam o merge e a
    conversao, que nao tem progresso granular disponivel.
    """
    ultimo = 0.0

    def ao_progredir(stream, chunk, bytes_restantes: int) -> None:
        nonlocal ultimo
        total = stream.filesize or 1
        fracao = (total - bytes_restantes) / total
        valor = round(faixa.inicio + fracao * (faixa.fim - faixa.inicio), 1)

        # Escrever a cada chunk disputaria o lock do repositorio dezenas
        # de vezes por segundo para variacao invisivel na tela.
        if valor - ultimo < 0.5:
            return
        ultimo = valor
        repositorio.atualizar(job_id, progresso=valor)

    return ao_progredir


def _altura(stream) -> int:
    """Resolucao como numero, para ordenar. '1080p' -> 1080."""
    try:
        return int((stream.resolution or "0p").rstrip("p"))
    except ValueError:
        return 0


def _e_h264(stream) -> bool:
    """H.264 se identifica pelo prefixo 'avc1' no codec."""
    codecs = getattr(stream, "codecs", None) or []
    return any(str(c).startswith("avc1") for c in codecs)


def _melhor_video(yt: YouTube):
    """Melhor stream de video, respeitando a preferencia de codec.

    Ver `config.preferir_h264` para o trade-off: as resolucoes mais
    altas costumam existir apenas em AV1, que nao toca em QuickTime nem
    em players antigos. Se nao houver H.264, cai para a maior resolucao
    disponivel - melhor um arquivo em AV1 que nenhum arquivo.
    """
    disponiveis = list(
        yt.streams.filter(adaptive=True, only_video=True, file_extension="mp4")
    )
    if not disponiveis:
        return None

    if config.preferir_h264:
        compativeis = [s for s in disponiveis if _e_h264(s)]
        if compativeis:
            return max(compativeis, key=_altura)

    return max(disponiveis, key=_altura)


def _melhor_audio(yt: YouTube):
    """Maior bitrate disponivel em stream de audio."""
    return yt.streams.filter(only_audio=True).order_by("abr").desc().first()


def _baixar(stream, destino: Path, nome: str) -> Path:
    """Baixa uma stream com timeout.

    Sem `timeout` o pytubefix usa urlopen sem limite: uma conexao que
    trava segura a thread para sempre.
    """
    return Path(
        stream.download(
            output_path=str(destino),
            filename=nome,
            timeout=config.timeout_download,
            max_retries=config.tentativas_download,
        )
    )


def _registrar(caminho: Path, formato: FormatoSaida) -> ArquivoGerado:
    """Descreve um arquivo pronto, lendo o tamanho uma unica vez."""
    return ArquivoGerado(
        nome=caminho.name,
        formato=formato,
        tamanho_bytes=caminho.stat().st_size,
    )


def _metadados_opcionais(yt: YouTube) -> dict[str, object]:
    """Extrai os metadados de exibicao do video.

    Cada acesso e isolado porque nenhum deles e essencial: o pytubefix
    quebra por mudanca do YouTube com frequencia, e perder a thumbnail
    nao pode derrubar um download que de resto funcionaria. Metadado
    ausente vira None e o frontend nao renderiza aquele pedaco.

    O titulo NAO entra aqui de proposito - ele nomeia o arquivo final,
    entao sua ausencia e falha de extracao de verdade.
    """
    dados: dict[str, object] = {}
    for campo, ler in (
        ("autor", lambda: yt.author),
        ("duracao_segundos", lambda: yt.length),
        ("thumbnail", lambda: yt.thumbnail_url),
    ):
        try:
            dados[campo] = ler()
        except Exception:
            logger.warning("Metadado '%s' indisponivel", campo)
            dados[campo] = None
    return dados


@dataclass
class Midia:
    """Resultado de uma extracao bem-sucedida."""

    titulo_original: str
    caminho_audio: Path
    caminho_video: Path | None
    subtype_audio: str
    resolucao: str | None
    metadados: dict[str, object]

    @property
    def temporarios(self) -> list[Path]:
        return [p for p in (self.caminho_audio, self.caminho_video) if p]


def _baixar_midia(
    job_id: str,
    url: str,
    formato: FormatoSaida,
    pasta_job: Path,
    faixa: FaixaProgresso,
    cliente: str,
) -> Midia:
    """Extrai e baixa as streams usando UM cliente especifico.

    Levanta qualquer excecao que o pytubefix produzir - quem decide se
    vale tentar outro cliente e `_obter_midia`.
    """
    yt = YouTube(
        url,
        client=cliente,
        on_progress_callback=_callback_progresso(job_id, faixa),
    )
    titulo_original = yt.title
    stream_audio = _melhor_audio(yt)
    stream_video = _melhor_video(yt) if formato.inclui_video else None

    if stream_audio is None:
        raise ErroDownload(
            "Nenhuma stream de áudio disponível.", ErroCodigo.SEM_STREAM
        )
    if formato.inclui_video and stream_video is None:
        raise ErroDownload(
            "Nenhuma stream de vídeo disponível.", ErroCodigo.SEM_STREAM
        )

    repositorio.atualizar(
        job_id,
        titulo=titulo_original,
        resolucao=(
            stream_video.resolution if stream_video is not None else None
        ),
        **_metadados_opcionais(yt),
    )

    # Faixas escolhidas para que a barra so avance: com video, o audio
    # ocupa 0-30% e o video 30-90%.
    faixa.definir(0.0, 30.0 if stream_video is not None else 90.0)
    repositorio.atualizar(
        job_id, etapa="Baixando audio", etapa_codigo=EtapaJob.BAIXANDO_AUDIO
    )
    # A extensao vem do subtype real: assumir ".m4a" fazia o nome mentir
    # quando o YouTube entregava Opus em WebM.
    caminho_audio = _baixar(
        stream_audio, pasta_job, f"audio.{stream_audio.subtype}"
    )

    caminho_video = None
    if stream_video is not None:
        faixa.definir(30.0, 90.0)
        repositorio.atualizar(
            job_id,
            etapa=f"Baixando video {stream_video.resolution}",
            etapa_codigo=EtapaJob.BAIXANDO_VIDEO,
        )
        caminho_video = _baixar(
            stream_video, pasta_job, f"video.{stream_video.subtype}"
        )

    return Midia(
        titulo_original=titulo_original,
        caminho_audio=caminho_audio,
        caminho_video=caminho_video,
        subtype_audio=stream_audio.subtype,
        resolucao=(
            stream_video.resolution if stream_video is not None else None
        ),
        metadados={},
    )


def _obter_midia(
    job_id: str,
    url: str,
    formato: FormatoSaida,
    pasta_job: Path,
    faixa: FaixaProgresso,
) -> Midia:
    """Tenta cada cliente configurado ate um entregar a midia.

    POR QUE O FALLBACK EXISTE: o YouTube passou a exigir PoToken no
    cliente WEB. As streams de alta resolucao aparecem normalmente na
    listagem e so falham no meio do download, com SABRError. Nao da para
    escolher o cliente certo antes de tentar - a unica forma de saber e
    baixando. Sem isso, "baixar em 1080p" simplesmente nao funcionava.

    Uma falha deixa arquivos parciais para tras; a pasta e limpa antes
    da proxima tentativa para que a stream truncada de um cliente nao
    seja confundida com o download completo do seguinte.
    """
    ultima_excecao: Exception | None = None

    for cliente in config.clientes_youtube:
        try:
            midia = _baixar_midia(
                job_id, url, formato, pasta_job, faixa, cliente
            )
            logger.info("Job %s extraido com o cliente %s", job_id, cliente)
            return midia
        except Exception as exc:
            ultima_excecao = exc
            logger.warning(
                "Job %s: cliente %s falhou (%s: %s)",
                job_id,
                cliente,
                type(exc).__name__,
                str(exc)[:120],
            )
            for restante in pasta_job.glob("*"):
                restante.unlink(missing_ok=True)
            faixa.definir(0.0, 90.0)

    # Se a ultima falha ja era um erro de negocio diagnosticado (como
    # "nenhuma stream de audio"), ela e mais informativa que a mensagem
    # generica de extracao - embrulhar so esconderia a causa real.
    if isinstance(ultima_excecao, ErroDownload):
        raise ultima_excecao

    raise ErroExtracao(
        f"Não foi possível baixar este vídeo "
        f"({type(ultima_excecao).__name__}). Ele pode estar indisponível, "
        f"privado, com restrição regional, ou o YouTube pode ter mudado a "
        f"forma de entregar as streams."
    ) from ultima_excecao


def limpar_expirados() -> int:
    """Remove jobs vencidos da memoria e seus arquivos do disco."""
    ids = repositorio.expirar(config.ttl_jobs_segundos, config.max_jobs)
    for job_id in ids:
        shutil.rmtree(config.pasta_downloads / job_id, ignore_errors=True)
    if ids:
        logger.info("Removidos %d jobs expirados", len(ids))
    return len(ids)


def processar(job_id: str, url: str, formato: FormatoSaida) -> None:
    """Executa o download completo. Roda em background.

    Nunca propaga excecao: qualquer falha vira status ERRO no job, para
    o frontend exibir. Um worker que levanta excecao mata o job em
    silencio e o usuario fica olhando uma barra parada.
    """
    pasta_job = config.pasta_downloads / job_id
    temporarios: list[Path] = []
    faixa = FaixaProgresso()
    concluiu = False

    with _semaforo:
        try:
            if not shutil.which("ffmpeg"):
                raise ErroDownload(
                    "ffmpeg não encontrado no PATH.",
                    ErroCodigo.FFMPEG_AUSENTE,
                )

            pasta_job.mkdir(parents=True, exist_ok=True)
            repositorio.atualizar(
                job_id,
                status=StatusJob.BAIXANDO,
                etapa="Consultando video",
                etapa_codigo=EtapaJob.CONSULTANDO,
            )

            midia = _obter_midia(job_id, url, formato, pasta_job, faixa)
            temporarios.extend(midia.temporarios)

            titulo = sanitizar_nome(midia.titulo_original)
            caminho_audio = midia.caminho_audio
            caminho_video = midia.caminho_video

            # --- pos-processamento ----------------------------------
            repositorio.atualizar(
                job_id, status=StatusJob.PROCESSANDO, progresso=92.0
            )
            gerados: list[ArquivoGerado] = []

            if caminho_video is not None:
                repositorio.atualizar(
                    job_id,
                    etapa="Unindo video e audio",
                    etapa_codigo=EtapaJob.UNINDO,
                )
                saida_mp4 = pasta_job / f"{titulo}.mp4"
                # -map explicito: com dois inputs, deixar o ffmpeg
                # escolher sozinho e depender de comportamento default.
                codec_audio = (
                    ["-c:a", "copy"]
                    if midia.subtype_audio == "mp4"
                    else ["-c:a", "aac", "-b:a", config.audio_bitrate]
                )
                rodar_ffmpeg(
                    [
                        "-i", str(caminho_video),
                        "-i", str(caminho_audio),
                        "-map", "0:v:0",
                        "-map", "1:a:0",
                        "-c:v", "copy",
                        *codec_audio,
                        "-movflags", "+faststart",
                        "-y", str(saida_mp4),
                    ]
                )
                gerados.append(_registrar(saida_mp4, FormatoSaida.MP4))

            if formato.inclui_audio:
                repositorio.atualizar(
                    job_id,
                    etapa="Convertendo para MP3",
                    etapa_codigo=EtapaJob.CONVERTENDO,
                    progresso=96.0,
                )
                saida_mp3 = pasta_job / f"{titulo}.mp3"
                rodar_ffmpeg(
                    [
                        "-i", str(caminho_audio),
                        "-vn",
                        "-acodec", "libmp3lame",
                        "-b:a", config.audio_bitrate,
                        "-y", str(saida_mp3),
                    ]
                )
                gerados.append(_registrar(saida_mp3, FormatoSaida.MP3))

            repositorio.atualizar(
                job_id,
                status=StatusJob.CONCLUIDO,
                progresso=100.0,
                etapa="Concluido",
                etapa_codigo=EtapaJob.CONCLUIDO,
                arquivos=gerados,
            )
            concluiu = True
            logger.info("Job %s concluido: %s", job_id, gerados)

        except ErroDownload as exc:
            logger.warning("Job %s falhou [%s]: %s", job_id, exc.codigo, exc)
            repositorio.atualizar(
                job_id,
                status=StatusJob.ERRO,
                etapa="Falhou",
                etapa_codigo=EtapaJob.FALHOU,
                erro=str(exc),
                erro_codigo=exc.codigo,
            )
        except Exception as exc:
            logger.exception("Job %s levantou excecao inesperada", job_id)
            repositorio.atualizar(
                job_id,
                status=StatusJob.ERRO,
                etapa="Falhou",
                etapa_codigo=EtapaJob.FALHOU,
                erro=f"Erro inesperado: {type(exc).__name__}: {exc}",
                erro_codigo=ErroCodigo.INESPERADO,
            )
        finally:
            for caminho in temporarios:
                caminho.unlink(missing_ok=True)
            # Em caso de falha, a pasta inteira vai embora - inclusive
            # saidas parciais que o `temporarios` nunca chegou a
            # registrar, como um mp4 ja gravado antes de o mp3 falhar.
            if not concluiu:
                shutil.rmtree(pasta_job, ignore_errors=True)
