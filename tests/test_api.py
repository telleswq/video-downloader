"""Testes da API.

ATENCAO: o TestClient executa BackgroundTasks de forma SINCRONA. Sem
substituir "processar" por um no-op, cada teste de criacao dispararia um
download real. Por isso o autouse fixture abaixo.
"""

import pytest
from fastapi.testclient import TestClient

from app.config import config
from app.jobs import FormatoSaida, StatusJob, repositorio
from app.main import app

cliente = TestClient(app)


@pytest.fixture(autouse=True)
def sem_download_real(monkeypatch):
    """Neutraliza o worker em todos os testes deste modulo."""
    monkeypatch.setattr("app.main.processar", lambda *a, **k: None)


class TestSaude:
    def test_healthcheck_responde(self):
        r = cliente.get("/api/saude")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


class TestCriacaoDeJob:
    def test_url_valida_retorna_202_com_id(self):
        r = cliente.post(
            "/api/jobs",
            json={"url": "https://www.youtube.com/watch?v=abc", "formato": "mp4"},
        )
        assert r.status_code == 202
        assert len(r.json()["id"]) == 8

    def test_url_de_outro_dominio_e_rejeitada(self):
        r = cliente.post(
            "/api/jobs", json={"url": "https://vimeo.com/123", "formato": "mp4"}
        )
        assert r.status_code == 422

    def test_url_sem_protocolo_e_rejeitada(self):
        r = cliente.post(
            "/api/jobs", json={"url": "youtube.com/watch?v=abc"}
        )
        assert r.status_code == 422

    def test_formato_invalido_e_rejeitado(self):
        r = cliente.post(
            "/api/jobs",
            json={"url": "https://youtu.be/abc", "formato": "avi"},
        )
        assert r.status_code == 422


class TestConsultaDeStatus:
    def test_job_inexistente_retorna_404(self):
        assert cliente.get("/api/jobs/naoexiste").status_code == 404

    def test_retorna_estado_atual_do_job(self):
        job = repositorio.criar("https://youtu.be/abc", FormatoSaida.MP3)
        repositorio.atualizar(
            job.id, status=StatusJob.BAIXANDO, progresso=33.0
        )

        dados = cliente.get(f"/api/jobs/{job.id}").json()
        assert dados["status"] == "baixando"
        assert dados["progresso"] == 33.0


class TestEntregaDeArquivo:
    def test_arquivo_inexistente_retorna_404(self):
        assert cliente.get("/api/arquivos/fantasma.mp4").status_code == 404

    def test_path_traversal_e_bloqueado(self):
        r = cliente.get("/api/arquivos/..%2F..%2Fpyproject.toml")
        assert r.status_code == 404

    def test_arquivo_existente_e_entregue(self):
        alvo = config.pasta_downloads / "teste_api.txt"
        alvo.write_text("conteudo", encoding="utf-8")
        try:
            r = cliente.get("/api/arquivos/teste_api.txt")
            assert r.status_code == 200
            assert r.text == "conteudo"
        finally:
            alvo.unlink(missing_ok=True)
