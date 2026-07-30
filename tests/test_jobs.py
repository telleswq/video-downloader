"""Testes do dominio de jobs."""

import pytest

from app.jobs import FormatoSaida, Job, RepositorioJobs, StatusJob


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


class TestSerializacao:
    def test_to_dict_produz_tipos_json(self):
        job = Job(id="abc", url="https://youtu.be/x", formato=FormatoSaida.MP4)
        dados = job.to_dict()

        assert isinstance(dados["status"], str)
        assert isinstance(dados["formato"], str)
        assert dados["status"] == "pendente"
        assert dados["formato"] == "mp4"
