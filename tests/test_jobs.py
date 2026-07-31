"""Testes do dominio de jobs."""

import threading

import pytest

from app.jobs import (
    ErroCodigo,
    EtapaJob,
    FormatoSaida,
    Job,
    RepositorioJobs,
    StatusJob,
)


@pytest.fixture
def repo() -> RepositorioJobs:
    """Repositorio limpo para cada teste - evita vazamento de estado."""
    return RepositorioJobs()


class TestFormatoSaida:
    def test_mp4_inclui_video_mas_nao_audio_isolado(self):
        assert FormatoSaida.MP4.inclui_video is True
        assert FormatoSaida.MP4.inclui_audio is False

    def test_mp3_inclui_audio_mas_nao_video(self):
        assert FormatoSaida.MP3.inclui_video is False
        assert FormatoSaida.MP3.inclui_audio is True

    def test_ambos_inclui_os_dois(self):
        assert FormatoSaida.AMBOS.inclui_video is True
        assert FormatoSaida.AMBOS.inclui_audio is True


class TestRepositorioJobs:
    def test_criar_gera_id_unico(self, repo: RepositorioJobs):
        a = repo.criar("https://youtu.be/aaa", FormatoSaida.MP4)
        b = repo.criar("https://youtu.be/bbb", FormatoSaida.MP4)
        assert a.id != b.id
        assert repo.total() == 2

    def test_job_nasce_pendente(self, repo: RepositorioJobs):
        job = repo.criar("https://youtu.be/aaa", FormatoSaida.MP3)
        assert job.status is StatusJob.PENDENTE
        assert job.etapa_codigo is EtapaJob.NA_FILA
        assert job.progresso == 0.0
        assert job.arquivos == []

    def test_obter_retorna_none_para_id_inexistente(self, repo):
        assert repo.obter("naoexiste") is None

    def test_atualizar_altera_campos(self, repo: RepositorioJobs):
        job = repo.criar("https://youtu.be/aaa", FormatoSaida.MP4)
        repo.atualizar(job.id, status=StatusJob.BAIXANDO, progresso=42.5)

        atualizado = repo.obter(job.id)
        assert atualizado is not None
        assert atualizado.status is StatusJob.BAIXANDO
        assert atualizado.progresso == 42.5

    def test_atualizar_campo_inexistente_falha_alto(self, repo):
        job = repo.criar("https://youtu.be/aaa", FormatoSaida.MP4)
        with pytest.raises(AttributeError, match="campo_fantasma"):
            repo.atualizar(job.id, campo_fantasma="x")

    def test_atualizar_job_inexistente_nao_explode(self, repo):
        repo.atualizar("naoexiste", progresso=50.0)

    def test_remover(self, repo: RepositorioJobs):
        job = repo.criar("https://youtu.be/aaa", FormatoSaida.MP4)
        assert repo.remover(job.id) is True
        assert repo.remover(job.id) is False
        assert repo.obter(job.id) is None


class TestIsolamentoDoSnapshot:
    """obter() nunca pode devolver a instancia viva.

    Devolver a referencia deixava a leitura fora do lock: o worker
    escreve status, progresso e arquivos em setattr sequenciais, e o
    polling podia interceptar no meio.
    """

    def test_obter_devolve_copia(self, repo: RepositorioJobs):
        job = repo.criar("https://youtu.be/aaa", FormatoSaida.MP4)
        primeiro = repo.obter(job.id)
        repo.atualizar(job.id, progresso=99.0)

        assert primeiro.progresso == 0.0
        assert repo.obter(job.id).progresso == 99.0

    def test_mutar_o_snapshot_nao_afeta_o_repositorio(self, repo):
        job = repo.criar("https://youtu.be/aaa", FormatoSaida.MP4)
        snapshot = repo.obter(job.id)
        snapshot.status = StatusJob.CONCLUIDO
        snapshot.arquivos.append("intruso.mp4")

        armazenado = repo.obter(job.id)
        assert armazenado.status is StatusJob.PENDENTE
        assert armazenado.arquivos == []

    def test_criar_tambem_devolve_copia(self, repo: RepositorioJobs):
        job = repo.criar("https://youtu.be/aaa", FormatoSaida.MP4)
        job.progresso = 50.0
        assert repo.obter(job.id).progresso == 0.0

    def test_leitura_concorrente_nunca_ve_estado_parcial(self, repo):
        """Escritor e leitor em paralelo, como worker e polling.

        Nenhuma leitura pode mostrar status CONCLUIDO com a lista de
        arquivos ainda vazia.
        """
        job = repo.criar("https://youtu.be/aaa", FormatoSaida.MP4)
        parar = threading.Event()
        inconsistencias: list[Job] = []

        def escrever():
            for _ in range(300):
                repo.atualizar(
                    job.id, status=StatusJob.PENDENTE, arquivos=[]
                )
                repo.atualizar(
                    job.id,
                    status=StatusJob.CONCLUIDO,
                    arquivos=["saida.mp4"],
                )
            parar.set()

        def ler():
            while not parar.is_set():
                atual = repo.obter(job.id)
                if atual.status is StatusJob.CONCLUIDO and not atual.arquivos:
                    inconsistencias.append(atual)

        escritor = threading.Thread(target=escrever)
        leitor = threading.Thread(target=ler)
        escritor.start()
        leitor.start()
        escritor.join()
        leitor.join()

        assert inconsistencias == []


class TestExpiracao:
    def test_remove_jobs_vencidos(self, repo: RepositorioJobs):
        job = repo.criar("https://youtu.be/aaa", FormatoSaida.MP4)
        removidos = repo.expirar(ttl_segundos=0, maximo=100)

        assert removidos == [job.id]
        assert repo.total() == 0

    def test_preserva_jobs_dentro_do_ttl(self, repo: RepositorioJobs):
        repo.criar("https://youtu.be/aaa", FormatoSaida.MP4)
        assert repo.expirar(ttl_segundos=3600, maximo=100) == []
        assert repo.total() == 1

    def test_teto_de_tamanho_descarta_os_mais_antigos(self, repo):
        criados = [
            repo.criar(f"https://youtu.be/{i}", FormatoSaida.MP4)
            for i in range(5)
        ]
        removidos = repo.expirar(ttl_segundos=3600, maximo=2)

        assert repo.total() == 2
        assert criados[0].id in removidos
        assert criados[-1].id not in removidos


class TestSerializacao:
    def test_to_dict_produz_tipos_json(self):
        job = Job(id="abc", url="https://youtu.be/x", formato=FormatoSaida.MP4)
        dados = job.to_dict()

        assert isinstance(dados["status"], str)
        assert isinstance(dados["formato"], str)
        assert dados["status"] == "pendente"
        assert dados["formato"] == "mp4"
        assert dados["etapa_codigo"] == "na_fila"

    def test_to_dict_inclui_a_propriedade_derivada(self):
        job = Job(id="abc", url="https://youtu.be/x", formato=FormatoSaida.MP4)
        assert job.to_dict()["pode_tentar_novamente"] is False


class TestPodeTentarNovamente:
    @pytest.mark.parametrize(
        "codigo",
        [
            ErroCodigo.TIMEOUT,
            ErroCodigo.FFMPEG_FALHOU,
            ErroCodigo.INESPERADO,
            # O YouTube aplica deteccao de bot depois de varios
            # downloads seguidos e volta a responder minutos depois.
            ErroCodigo.EXTRACAO_FALHOU,
        ],
    )
    def test_falhas_transitorias_permitem_retentar(self, codigo):
        job = Job(
            id="a",
            url="https://youtu.be/x",
            formato=FormatoSaida.MP4,
            erro_codigo=codigo,
        )
        assert job.pode_tentar_novamente is True

    @pytest.mark.parametrize(
        "codigo",
        [ErroCodigo.FFMPEG_AUSENTE, ErroCodigo.SEM_STREAM],
    )
    def test_falhas_permanentes_nao_permitem_retentar(self, codigo):
        job = Job(
            id="a",
            url="https://youtu.be/x",
            formato=FormatoSaida.MP4,
            erro_codigo=codigo,
        )
        assert job.pode_tentar_novamente is False
