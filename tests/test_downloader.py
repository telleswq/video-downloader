"""Testes do downloader.

Nenhum teste toca a rede ou executa ffmpeg de verdade. A suite precisa
rodar em CI, offline, em segundos.
"""

import subprocess
from pathlib import Path

import pytest

from app.config import config
from app.downloader import (
    ErroDownload,
    FaixaProgresso,
    _callback_progresso,
    _melhor_video,
    limpar_expirados,
    processar,
    rodar_ffmpeg,
    sanitizar_nome,
)
from app.jobs import ErroCodigo, EtapaJob, FormatoSaida, StatusJob, repositorio


@pytest.fixture(autouse=True)
def repositorio_limpo():
    """Isola o repositorio global entre testes.

    Sem isso o estado de um teste vaza para o proximo - e a suite passa
    a depender da ordem de execucao.
    """
    repositorio.limpar()
    yield
    repositorio.limpar()


@pytest.fixture
def downloads(tmp_path: Path, monkeypatch) -> Path:
    """Aponta a pasta de downloads para um diretorio descartavel."""
    monkeypatch.setattr(config, "pasta_downloads", tmp_path)
    return tmp_path


class FalsaStream:
    """Stream de teste que grava um arquivo real no destino."""

    def __init__(
        self,
        subtype: str = "mp4",
        resolution: str | None = None,
        filesize: int = 1000,
    ) -> None:
        self.subtype = subtype
        self.resolution = resolution
        self.filesize = filesize

    def download(
        self,
        output_path: str,
        filename: str,
        timeout: int | None = None,
        max_retries: int = 0,
    ) -> str:
        self.timeout_recebido = timeout
        caminho = Path(output_path) / filename
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(b"conteudo")
        return str(caminho)


class FalsoYouTube:
    def __init__(self, url, client=None, on_progress_callback=None) -> None:
        self.title = "Meu Video"
        self.author = "Canal de Teste"
        self.length = 212
        self.thumbnail_url = "https://i.ytimg.com/vi/x/hq.jpg"


@pytest.fixture
def youtube_falso(monkeypatch):
    """Substitui a extracao por streams sinteticas."""

    def instalar(audio: FalsaStream, video: FalsaStream | None):
        monkeypatch.setattr("app.downloader.YouTube", FalsoYouTube)
        monkeypatch.setattr("app.downloader.shutil.which", lambda _: "/ffmpeg")
        monkeypatch.setattr("app.downloader._melhor_audio", lambda yt: audio)
        monkeypatch.setattr("app.downloader._melhor_video", lambda yt: video)

    return instalar


@pytest.fixture
def ffmpeg_espiao(monkeypatch) -> list[list[str]]:
    """Captura as chamadas ao ffmpeg sem executa-lo.

    Grava um arquivo no caminho de saida porque o ffmpeg real gravaria:
    o downloader le o tamanho do resultado para montar ArquivoGerado. Um
    espiao que so registra argumentos deixaria o teste passar por um
    caminho que nao existe em producao.
    """
    chamadas: list[list[str]] = []

    def espiao(argumentos: list[str]) -> None:
        chamadas.append(argumentos)
        Path(argumentos[-1]).write_bytes(b"midia processada")

    monkeypatch.setattr("app.downloader.rodar_ffmpeg", espiao)
    return chamadas


class TestSanitizarNome:
    def test_remove_caracteres_invalidos(self):
        assert sanitizar_nome('a/b:c*d?e"f') == "abcdef"

    def test_colapsa_espacos_repetidos(self):
        assert sanitizar_nome("Meu    Video   Legal") == "Meu Video Legal"

    def test_remove_pontos_e_espacos_das_bordas(self):
        assert sanitizar_nome("  video.  ") == "video"

    def test_trunca_no_limite_configurado(self):
        resultado = sanitizar_nome("a" * 500)
        assert len(resultado) == config.tamanho_max_nome

    def test_remove_espaco_deixado_pelo_truncamento(self):
        # O corte pode cair logo depois de um espaco; o nome nao pode
        # terminar com ele.
        nome = "a" * (config.tamanho_max_nome - 1) + " bbb"
        assert sanitizar_nome(nome) == "a" * (config.tamanho_max_nome - 1)

    def test_nome_vazio_vira_fallback(self):
        assert sanitizar_nome("///???") == "video"

    def test_preserva_acentos(self):
        assert sanitizar_nome("Ação e Emoção") == "Ação e Emoção"

    def test_remove_traco_inicial(self):
        # Um titulo assim viraria flag do ffmpeg em vez de caminho.
        assert sanitizar_nome("-y") == "y"
        assert sanitizar_nome("--version") == "version"

    def test_titulo_so_de_tracos_vira_fallback(self):
        assert sanitizar_nome("---") == "video"


class TestRodarFfmpeg:
    def test_sucesso_nao_levanta(self, monkeypatch):
        def falso_run(*args, **kwargs):
            return subprocess.CompletedProcess(args, 0, "", "")

        monkeypatch.setattr(subprocess, "run", falso_run)
        rodar_ffmpeg(["-i", "entrada.mp4", "saida.mp3"])

    def test_codigo_de_erro_nao_vaza_stderr_ao_cliente(self, monkeypatch):
        def falso_run(*args, **kwargs):
            return subprocess.CompletedProcess(
                args, 1, "", "Invalid data found em /Users/fulano/x.mp4"
            )

        monkeypatch.setattr(subprocess, "run", falso_run)
        with pytest.raises(ErroDownload) as capturado:
            rodar_ffmpeg(["-i", "x"])

        # O stderr carrega caminhos absolutos do servidor: fica no log.
        assert "/Users/fulano" not in str(capturado.value)
        assert capturado.value.codigo is ErroCodigo.FFMPEG_FALHOU

    def test_timeout_vira_erro_legivel(self, monkeypatch):
        def falso_run(*args, **kwargs):
            raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=1)

        monkeypatch.setattr(subprocess, "run", falso_run)
        with pytest.raises(ErroDownload, match="excedeu") as capturado:
            rodar_ffmpeg(["-i", "x"])
        assert capturado.value.codigo is ErroCodigo.TIMEOUT

    def test_binario_ausente_vira_erro_legivel(self, monkeypatch):
        def falso_run(*args, **kwargs):
            raise FileNotFoundError

        monkeypatch.setattr(subprocess, "run", falso_run)
        with pytest.raises(ErroDownload, match="PATH") as capturado:
            rodar_ffmpeg(["-i", "x"])
        assert capturado.value.codigo is ErroCodigo.FFMPEG_AUSENTE


class TestCallbackProgresso:
    def test_mapeia_a_stream_para_a_faixa_da_fase(self):
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.AMBOS)
        faixa = FaixaProgresso()
        faixa.definir(30.0, 90.0)
        callback = _callback_progresso(job.id, faixa)

        stream = FalsaStream(filesize=100)
        callback(stream, b"", 50)  # metade baixada

        # Metade de 30-90 e 60, nao 45: a fase de video comeca em 30.
        assert repositorio.obter(job.id).progresso == 60.0

    def test_progresso_nunca_retrocede_entre_fases(self):
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.AMBOS)
        faixa = FaixaProgresso()
        callback = _callback_progresso(job.id, faixa)
        stream = FalsaStream(filesize=100)

        faixa.definir(0.0, 30.0)
        callback(stream, b"", 0)  # audio 100% -> 30
        fim_do_audio = repositorio.obter(job.id).progresso

        faixa.definir(30.0, 90.0)
        callback(stream, b"", 99)  # video 1% -> 30.6
        inicio_do_video = repositorio.obter(job.id).progresso

        assert fim_do_audio == 30.0
        assert inicio_do_video >= fim_do_audio


class TestProcessarCaminhoFeliz:
    def test_mp4_une_streams_sem_reencodar(
        self, downloads, youtube_falso, ffmpeg_espiao
    ):
        youtube_falso(FalsaStream("mp4"), FalsaStream("mp4", "1080p"))
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)

        processar(job.id, job.url, job.formato)
        atualizado = repositorio.obter(job.id)

        assert atualizado.status is StatusJob.CONCLUIDO
        assert atualizado.etapa_codigo is EtapaJob.CONCLUIDO
        assert atualizado.progresso == 100.0
        assert [a.nome for a in atualizado.arquivos] == ["Meu Video.mp4"]
        assert atualizado.resolucao == "1080p"

        # A tese do projeto: copiar os fluxos, nunca reencodar.
        assert len(ffmpeg_espiao) == 1
        argumentos = ffmpeg_espiao[0]
        assert "-c:v" in argumentos
        assert argumentos[argumentos.index("-c:v") + 1] == "copy"
        assert argumentos[argumentos.index("-c:a") + 1] == "copy"
        assert "-map" in argumentos
        assert "+faststart" in argumentos

    def test_audio_webm_precisa_ser_reencodado(
        self, downloads, youtube_falso, ffmpeg_espiao
    ):
        # Opus em WebM nao entra em mp4 por copia - aqui reencodar e
        # inevitavel, e o teste documenta a excecao a regra.
        youtube_falso(FalsaStream("webm"), FalsaStream("mp4", "720p"))
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)

        processar(job.id, job.url, job.formato)

        argumentos = ffmpeg_espiao[0]
        assert argumentos[argumentos.index("-c:a") + 1] == "aac"

    def test_extensao_do_temporario_segue_o_subtype_real(
        self, downloads, youtube_falso, ffmpeg_espiao
    ):
        youtube_falso(FalsaStream("webm"), None)
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)

        processar(job.id, job.url, job.formato)

        entrada = ffmpeg_espiao[0][1]
        assert entrada.endswith("audio.webm")

    def test_ambos_gera_os_dois_arquivos(
        self, downloads, youtube_falso, ffmpeg_espiao
    ):
        youtube_falso(FalsaStream("mp4"), FalsaStream("mp4", "1080p"))
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.AMBOS)

        processar(job.id, job.url, job.formato)

        arquivos = repositorio.obter(job.id).arquivos
        assert [a.nome for a in arquivos] == [
            "Meu Video.mp4",
            "Meu Video.mp3",
        ]
        assert [a.formato for a in arquivos] == [
            FormatoSaida.MP4,
            FormatoSaida.MP3,
        ]
        assert all(a.tamanho_bytes > 0 for a in arquivos)
        assert len(ffmpeg_espiao) == 2

    def test_temporarios_sao_apagados_e_saida_permanece(
        self, downloads, youtube_falso, ffmpeg_espiao
    ):
        youtube_falso(FalsaStream("mp4"), FalsaStream("mp4", "1080p"))
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)

        processar(job.id, job.url, job.formato)

        pasta_job = downloads / job.id
        restantes = {p.name for p in pasta_job.iterdir()}
        assert "audio.mp4" not in restantes
        assert "video.mp4" not in restantes

    def test_cada_job_tem_pasta_propria(
        self, downloads, youtube_falso, ffmpeg_espiao
    ):
        # A colisao de nomes entre jobs concorrentes era real: derivar o
        # caminho so do titulo fazia um job apagar o temporario do outro.
        youtube_falso(FalsaStream("mp4"), FalsaStream("mp4", "1080p"))
        a = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)
        b = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)

        processar(a.id, a.url, a.formato)
        processar(b.id, b.url, b.formato)

        # Mesmo titulo, mesmo formato: nenhum caminho pode coincidir.
        saida_a, saida_b = (chamada[-1] for chamada in ffmpeg_espiao)
        assert saida_a != saida_b
        assert saida_a.startswith(str(downloads / a.id))
        assert saida_b.startswith(str(downloads / b.id))

        entradas_a = set(ffmpeg_espiao[0])
        entradas_b = set(ffmpeg_espiao[1])
        assert entradas_a.isdisjoint(
            {c for c in entradas_b if str(downloads) in c}
        )

    def test_metadados_de_exibicao_sao_capturados(
        self, downloads, youtube_falso, ffmpeg_espiao
    ):
        youtube_falso(FalsaStream("mp4"), FalsaStream("mp4", "1080p"))
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)

        processar(job.id, job.url, job.formato)

        atualizado = repositorio.obter(job.id)
        assert atualizado.titulo == "Meu Video"
        assert atualizado.autor == "Canal de Teste"
        assert atualizado.duracao_segundos == 212
        assert atualizado.thumbnail.startswith("https://")
        assert atualizado.resolucao == "1080p"

    def test_metadado_quebrado_nao_derruba_o_download(
        self, downloads, youtube_falso, ffmpeg_espiao, monkeypatch
    ):
        """O pytubefix quebra por mudanca do YouTube com frequencia.

        Perder a thumbnail nao pode inutilizar um download que de resto
        funcionaria - o campo vira None e o frontend nao o renderiza.
        """

        class SemThumbnail:
            def __init__(self, url, client=None, on_progress_callback=None):
                self.title = "Meu Video"
                self.author = "Canal de Teste"
                self.length = 212

            @property
            def thumbnail_url(self):
                raise KeyError("thumbnail")

        youtube_falso(FalsaStream("mp4"), None)
        monkeypatch.setattr("app.downloader.YouTube", SemThumbnail)
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)

        processar(job.id, job.url, job.formato)

        atualizado = repositorio.obter(job.id)
        assert atualizado.status is StatusJob.CONCLUIDO
        assert atualizado.thumbnail is None
        assert atualizado.autor == "Canal de Teste"

    def test_tamanho_do_arquivo_vem_do_disco(
        self, downloads, youtube_falso, ffmpeg_espiao
    ):
        youtube_falso(FalsaStream("mp4"), None)
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)

        processar(job.id, job.url, job.formato)

        arquivo = repositorio.obter(job.id).arquivos[0]
        caminho = downloads / job.id / arquivo.nome
        assert arquivo.tamanho_bytes == caminho.stat().st_size

    def test_download_recebe_timeout(
        self, downloads, youtube_falso, ffmpeg_espiao
    ):
        # Sem timeout, uma conexao travada segura a thread para sempre.
        audio = FalsaStream("mp4")
        youtube_falso(audio, None)
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)

        processar(job.id, job.url, job.formato)

        assert audio.timeout_recebido == config.timeout_download


class TestSelecaoDeVideo:
    """Compatibilidade x resolucao - ver config.preferir_h264.

    O YouTube so entrega as resolucoes mais altas em AV1, que nao toca
    em QuickTime nem em players antigos. Um arquivo que baixa certo e
    nao abre e o pior resultado possivel.
    """

    class Falsa:
        def __init__(self, resolution, codecs):
            self.resolution = resolution
            self.codecs = codecs

    class FalsasStreams:
        def __init__(self, streams):
            self._streams = streams

        def filter(self, **kwargs):
            return self._streams

    def _yt(self, streams):
        class Yt:
            pass

        yt = Yt()
        yt.streams = self.FalsasStreams(streams)
        return yt

    def test_prefere_h264_mesmo_em_resolucao_menor(self, monkeypatch):
        monkeypatch.setattr(config, "preferir_h264", True)
        streams = [
            self.Falsa("1080p", ["av01.0.08M.08"]),
            self.Falsa("720p", ["avc1.4d401f"]),
        ]

        escolhido = _melhor_video(self._yt(streams))
        assert escolhido.resolution == "720p"

    def test_sem_preferencia_pega_a_maior_resolucao(self, monkeypatch):
        monkeypatch.setattr(config, "preferir_h264", False)
        streams = [
            self.Falsa("1080p", ["av01.0.08M.08"]),
            self.Falsa("720p", ["avc1.4d401f"]),
        ]

        escolhido = _melhor_video(self._yt(streams))
        assert escolhido.resolution == "1080p"

    def test_sem_h264_cai_para_o_disponivel(self, monkeypatch):
        """Melhor um arquivo em AV1 que nenhum arquivo."""
        monkeypatch.setattr(config, "preferir_h264", True)
        streams = [
            self.Falsa("1080p", ["av01.0.08M.08"]),
            self.Falsa("480p", ["av01.0.04M.08"]),
        ]

        escolhido = _melhor_video(self._yt(streams))
        assert escolhido.resolution == "1080p"

    def test_escolhe_a_maior_entre_varios_h264(self, monkeypatch):
        monkeypatch.setattr(config, "preferir_h264", True)
        streams = [
            self.Falsa("360p", ["avc1.4d401e"]),
            self.Falsa("720p", ["avc1.4d401f"]),
            self.Falsa("480p", ["avc1.4d401e"]),
        ]

        escolhido = _melhor_video(self._yt(streams))
        assert escolhido.resolution == "720p"

    def test_sem_streams_devolve_none(self):
        assert _melhor_video(self._yt([])) is None


class TestFallbackDeClientes:
    """O YouTube derruba clientes sem aviso; o job nao pode morrer junto.

    A falha caracteristica (SABRError por PoToken) so aparece no meio do
    download: as streams sao listadas normalmente e quebram ao baixar.
    Por isso o fallback envolve extracao E download, nao so a consulta.
    """

    def test_cai_para_o_proximo_cliente_quando_o_primeiro_falha(
        self, downloads, monkeypatch, ffmpeg_espiao
    ):
        monkeypatch.setattr(
            config, "clientes_youtube", ("QUEBRADO", "FUNCIONAL")
        )
        monkeypatch.setattr("app.downloader.shutil.which", lambda _: "/ffmpeg")
        monkeypatch.setattr(
            "app.downloader._melhor_audio", lambda yt: FalsaStream("mp4")
        )
        monkeypatch.setattr("app.downloader._melhor_video", lambda yt: None)

        usados: list[str] = []

        def youtube(url, client=None, on_progress_callback=None):
            usados.append(client)
            if client == "QUEBRADO":
                raise RuntimeError("SABR Maximum reload attempts reached")
            return FalsoYouTube(url)

        monkeypatch.setattr("app.downloader.YouTube", youtube)
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)

        processar(job.id, job.url, job.formato)

        assert usados == ["QUEBRADO", "FUNCIONAL"]
        assert repositorio.obter(job.id).status is StatusJob.CONCLUIDO

    def test_falha_no_download_tambem_dispara_o_fallback(
        self, downloads, monkeypatch, ffmpeg_espiao
    ):
        """O caso real: a stream lista bem e quebra ao baixar."""
        monkeypatch.setattr(config, "clientes_youtube", ("A", "B"))
        monkeypatch.setattr("app.downloader.shutil.which", lambda _: "/ffmpeg")
        monkeypatch.setattr("app.downloader.YouTube", FalsoYouTube)
        monkeypatch.setattr("app.downloader._melhor_video", lambda yt: None)

        tentativas: list[str] = []

        class StreamQueQuebraNoDownload(FalsaStream):
            def download(self, output_path, filename, **kwargs):
                tentativas.append("download")
                if len(tentativas) == 1:
                    # Deixa lixo parcial para tras, como um download
                    # interrompido de verdade.
                    parcial = Path(output_path) / filename
                    parcial.parent.mkdir(parents=True, exist_ok=True)
                    parcial.write_bytes(b"parcial")
                    raise RuntimeError("SABRError")
                return super().download(output_path, filename, **kwargs)

        monkeypatch.setattr(
            "app.downloader._melhor_audio",
            lambda yt: StreamQueQuebraNoDownload("mp4"),
        )
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)

        processar(job.id, job.url, job.formato)

        assert len(tentativas) == 2
        assert repositorio.obter(job.id).status is StatusJob.CONCLUIDO

    def test_parciais_sao_apagados_entre_tentativas(
        self, downloads, monkeypatch, ffmpeg_espiao
    ):
        """Uma stream truncada nao pode ser confundida com download bom.

        O pytubefix pula o download quando encontra o arquivo no destino,
        entao um parcial remanescente faria a tentativa seguinte
        "concluir" sobre bytes incompletos.
        """
        monkeypatch.setattr(config, "clientes_youtube", ("A", "B"))
        monkeypatch.setattr("app.downloader.shutil.which", lambda _: "/ffmpeg")
        monkeypatch.setattr("app.downloader._melhor_video", lambda yt: None)
        monkeypatch.setattr(
            "app.downloader._melhor_audio", lambda yt: FalsaStream("mp4")
        )

        vistos: list[list[str]] = []

        def youtube(url, client=None, on_progress_callback=None):
            pasta = downloads / job.id
            vistos.append(
                sorted(p.name for p in pasta.glob("*")) if pasta.is_dir() else []
            )
            if client == "A":
                (pasta).mkdir(parents=True, exist_ok=True)
                (pasta / "audio.mp4").write_bytes(b"truncado")
                raise RuntimeError("SABRError")
            return FalsoYouTube(url)

        monkeypatch.setattr("app.downloader.YouTube", youtube)
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)

        processar(job.id, job.url, job.formato)

        # Na segunda tentativa a pasta ja estava limpa.
        assert vistos[1] == []

    def test_erro_de_negocio_sobrevive_ao_fallback(
        self, downloads, monkeypatch, ffmpeg_espiao
    ):
        """"Sem stream de audio" e mais util que "falha de extracao"."""
        monkeypatch.setattr(config, "clientes_youtube", ("A", "B"))
        monkeypatch.setattr("app.downloader.shutil.which", lambda _: "/ffmpeg")
        monkeypatch.setattr("app.downloader.YouTube", FalsoYouTube)
        monkeypatch.setattr("app.downloader._melhor_audio", lambda yt: None)
        monkeypatch.setattr("app.downloader._melhor_video", lambda yt: None)

        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)
        processar(job.id, job.url, job.formato)

        assert repositorio.obter(job.id).erro_codigo is ErroCodigo.SEM_STREAM

    def test_todos_os_clientes_falhando_vira_erro_de_extracao(
        self, downloads, monkeypatch, ffmpeg_espiao
    ):
        monkeypatch.setattr(config, "clientes_youtube", ("A", "B", "C"))
        monkeypatch.setattr("app.downloader.shutil.which", lambda _: "/ffmpeg")

        def sempre_falha(*args, **kwargs):
            raise RuntimeError("SABRError")

        monkeypatch.setattr("app.downloader.YouTube", sempre_falha)
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)

        processar(job.id, job.url, job.formato)

        atualizado = repositorio.obter(job.id)
        assert atualizado.erro_codigo is ErroCodigo.EXTRACAO_FALHOU
        # Deteccao de bot e SABR sao intermitentes: o YouTube volta a
        # responder minutos depois. Vale oferecer nova tentativa.
        assert atualizado.pode_tentar_novamente is True


class TestProcessarFalhas:
    def test_ffmpeg_ausente_marca_job_como_erro(self, monkeypatch, downloads):
        monkeypatch.setattr("app.downloader.shutil.which", lambda _: None)

        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)
        processar(job.id, job.url, job.formato)

        atualizado = repositorio.obter(job.id)
        assert atualizado.status is StatusJob.ERRO
        assert atualizado.erro_codigo is ErroCodigo.FFMPEG_AUSENTE
        # Insistir num ffmpeg ausente nao muda nada.
        assert atualizado.pode_tentar_novamente is False

    def test_falha_de_extracao_vira_erro_legivel(self, monkeypatch, downloads):
        monkeypatch.setattr("app.downloader.shutil.which", lambda _: "/ffmpeg")

        def explode(*args, **kwargs):
            raise ValueError("boom")

        monkeypatch.setattr("app.downloader.YouTube", explode)

        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)
        processar(job.id, job.url, job.formato)

        atualizado = repositorio.obter(job.id)
        assert atualizado.status is StatusJob.ERRO
        assert atualizado.erro_codigo is ErroCodigo.EXTRACAO_FALHOU
        assert "ValueError" in atualizado.erro

    def test_erro_realmente_inesperado_nao_propaga(
        self, monkeypatch, downloads, youtube_falso
    ):
        # Este exercita o `except Exception` externo. A versao anterior
        # deste teste explodia dentro do YouTube, o que era capturado
        # pelo except interno e virava ErroExtracao - o handler generico
        # nunca era executado.
        youtube_falso(FalsaStream("mp4"), None)

        def explode(*args, **kwargs):
            raise RuntimeError("falha fora do bloco de extracao")

        monkeypatch.setattr("app.downloader.sanitizar_nome", explode)

        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)
        processar(job.id, job.url, job.formato)

        atualizado = repositorio.obter(job.id)
        assert atualizado.status is StatusJob.ERRO
        assert atualizado.erro_codigo is ErroCodigo.INESPERADO
        assert "RuntimeError" in atualizado.erro

    def test_sem_stream_de_audio_falha(
        self, monkeypatch, downloads, youtube_falso
    ):
        youtube_falso(None, None)
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)

        processar(job.id, job.url, job.formato)

        assert repositorio.obter(job.id).erro_codigo is ErroCodigo.SEM_STREAM

    def test_falha_apaga_a_pasta_do_job(
        self, monkeypatch, downloads, youtube_falso
    ):
        # Uma saida ja gravada antes da falha nao pode sobrar servivel.
        youtube_falso(FalsaStream("mp4"), FalsaStream("mp4", "1080p"))

        def ffmpeg_quebrado(argumentos):
            raise ErroDownload("falhou", ErroCodigo.FFMPEG_FALHOU)

        monkeypatch.setattr("app.downloader.rodar_ffmpeg", ffmpeg_quebrado)

        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)
        processar(job.id, job.url, job.formato)

        assert not (downloads / job.id).exists()
        assert repositorio.obter(job.id).pode_tentar_novamente is True


class TestLimparExpirados:
    def test_remove_job_vencido_e_sua_pasta(self, downloads, monkeypatch):
        monkeypatch.setattr(config, "ttl_jobs_segundos", 0)
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)
        pasta = downloads / job.id
        pasta.mkdir(parents=True)
        (pasta / "saida.mp4").write_bytes(b"x")

        assert limpar_expirados() == 1
        assert repositorio.obter(job.id) is None
        assert not pasta.exists()

    def test_preserva_job_dentro_do_ttl(self, downloads, monkeypatch):
        monkeypatch.setattr(config, "ttl_jobs_segundos", 3600)
        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)

        assert limpar_expirados() == 0
        assert repositorio.obter(job.id) is not None
