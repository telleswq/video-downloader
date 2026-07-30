"""Testes da API.

ATENCAO: o TestClient executa BackgroundTasks de forma SINCRONA. Sem
substituir "processar" por um no-op, cada teste de criacao dispararia um
download real. Por isso o autouse fixture abaixo.
"""

import asyncio
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config import config
from app.jobs import (
    ArquivoGerado,
    ErroCodigo,
    EtapaJob,
    FormatoSaida,
    StatusJob,
    repositorio,
)
from app.main import app, baixar_arquivo

cliente = TestClient(app)


@pytest.fixture(autouse=True)
def repositorio_limpo():
    """Isola o repositorio global entre testes."""
    repositorio.limpar()
    yield
    repositorio.limpar()


@pytest.fixture(autouse=True)
def downloads(tmp_path: Path, monkeypatch) -> Path:
    """Nenhum teste escreve na pasta de downloads real do projeto."""
    pasta = tmp_path / "downloads"
    pasta.mkdir()
    monkeypatch.setattr(config, "pasta_downloads", pasta)
    return pasta


@pytest.fixture(autouse=True)
def worker_espiao(monkeypatch) -> list[tuple]:
    """Neutraliza o worker e registra como ele foi agendado."""
    chamadas: list[tuple] = []
    monkeypatch.setattr(
        "app.main.processar", lambda *args: chamadas.append(args)
    )
    return chamadas


class TestSaude:
    def test_healthcheck_responde(self):
        r = cliente.get("/api/saude")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_reporta_ausencia_de_ffmpeg_como_degradado(self, monkeypatch):
        """Sem ffmpeg nenhum job conclui - o cliente precisa saber antes.

        Deixar cada download falhar individualmente esconde a causa
        real atras de uma mensagem por job.
        """
        monkeypatch.setattr("app.main.shutil.which", lambda _: None)

        dados = cliente.get("/api/saude").json()
        assert dados["status"] == "degradado"
        assert dados["ffmpeg"] is False

    def test_conta_apenas_jobs_em_andamento_como_ativos(self):
        repositorio.criar("https://youtu.be/a", FormatoSaida.MP4)
        concluido = repositorio.criar("https://youtu.be/b", FormatoSaida.MP4)
        repositorio.atualizar(concluido.id, status=StatusJob.CONCLUIDO)

        dados = cliente.get("/api/saude").json()
        assert dados["jobs_ativos"] == 1
        assert dados["jobs_em_memoria"] == 2


class TestMensagensDeValidacao:
    def test_mensagem_nao_vaza_prefixo_do_pydantic(self):
        """"Value error, " e detalhe da biblioteca, nao texto de produto.

        Sem a limpeza, a tela do usuario exibia literalmente
        "Value error, Apenas URLs do YouTube sao aceitas".
        """
        r = cliente.post("/api/jobs", json={"url": "https://vimeo.com/123"})

        assert r.status_code == 422
        mensagem = r.json()["detail"][0]["msg"]
        assert mensagem == "Apenas URLs do YouTube são aceitas"

    def test_resposta_de_validacao_permanece_serializavel(self):
        """O ctx do Pydantic carrega a excecao original, que nao e JSON."""
        r = cliente.post("/api/jobs", json={"url": "nao-e-url"})

        assert r.status_code == 422
        assert "ctx" not in r.json()["detail"][0]


class TestCors:
    def test_origem_do_frontend_e_liberada(self):
        r = cliente.get(
            "/api/saude", headers={"Origin": "http://localhost:3000"}
        )
        assert (
            r.headers["access-control-allow-origin"] == "http://localhost:3000"
        )

    def test_origem_desconhecida_nao_recebe_liberacao(self):
        """Sem este limite, qualquer site aberto no navegador do usuario
        poderia disparar downloads nesta maquina."""
        r = cliente.get("/api/saude", headers={"Origin": "https://evil.com"})
        assert "access-control-allow-origin" not in r.headers


class TestCriacaoDeJob:
    def test_url_valida_retorna_202_com_id(self):
        r = cliente.post(
            "/api/jobs",
            json={
                "url": "https://www.youtube.com/watch?v=abc",
                "formato": "mp4",
            },
        )
        assert r.status_code == 202
        assert len(r.json()["id"]) == 8

    def test_worker_e_agendado_com_os_argumentos_do_pedido(
        self, worker_espiao
    ):
        r = cliente.post(
            "/api/jobs",
            json={"url": "https://youtu.be/abc", "formato": "ambos"},
        )
        job_id = r.json()["id"]

        assert worker_espiao == [
            (job_id, "https://youtu.be/abc", FormatoSaida.AMBOS)
        ]

    def test_url_de_outro_dominio_e_rejeitada(self):
        r = cliente.post(
            "/api/jobs", json={"url": "https://vimeo.com/123", "formato": "mp4"}
        )
        assert r.status_code == 422

    def test_url_que_apenas_contem_youtube_e_rejeitada(self):
        # Passava na validacao por substring e virava requisicao
        # server-side para evil.com.
        r = cliente.post(
            "/api/jobs", json={"url": "https://evil.com/?ref=youtube.com"}
        )
        assert r.status_code == 422

    def test_url_sem_protocolo_e_rejeitada(self):
        r = cliente.post("/api/jobs", json={"url": "youtube.com/watch?v=abc"})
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

    def test_contrato_expoe_codigos_estaveis(self):
        """O frontend decide pelo codigo, nunca pelo texto em portugues."""
        job = repositorio.criar("https://youtu.be/abc", FormatoSaida.MP3)
        repositorio.atualizar(
            job.id,
            status=StatusJob.ERRO,
            etapa="Falhou",
            etapa_codigo=EtapaJob.FALHOU,
            erro="ffmpeg nao encontrado no PATH.",
            erro_codigo=ErroCodigo.FFMPEG_AUSENTE,
        )

        dados = cliente.get(f"/api/jobs/{job.id}").json()
        assert dados["etapa_codigo"] == "falhou"
        assert dados["erro_codigo"] == "ffmpeg_ausente"
        assert dados["pode_tentar_novamente"] is False
        assert dados["formato"] == "mp3"

    def test_resposta_nao_vaza_a_url_de_origem(self):
        """A URL pedida fica no dominio, nao no contrato publico.

        criado_em, por outro lado, e exposto de proposito: o frontend
        ordena o historico da sessao por ele.
        """
        job = repositorio.criar("https://youtu.be/segredo", FormatoSaida.MP4)
        dados = cliente.get(f"/api/jobs/{job.id}").json()

        assert "url" not in dados
        assert dados["criado_em"] == job.criado_em


class TestFilaCheia:
    def test_recusa_com_429_quando_a_fila_enche(self, monkeypatch):
        """Melhor recusar do que aceitar um job que ficara parado.

        Sem o teto, o pedido virava um job "pendente" que so comecaria
        minutos depois, sem nada na interface explicando a espera.
        """
        monkeypatch.setattr(config, "max_jobs_em_andamento", 2)
        for _ in range(2):
            repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)

        r = cliente.post("/api/jobs", json={"url": "https://youtu.be/novo"})
        assert r.status_code == 429
        assert "fila" in r.json()["detail"].lower()

    def test_job_terminado_libera_vaga(self, monkeypatch):
        monkeypatch.setattr(config, "max_jobs_em_andamento", 1)
        antigo = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)
        repositorio.atualizar(antigo.id, status=StatusJob.CONCLUIDO)

        r = cliente.post("/api/jobs", json={"url": "https://youtu.be/novo"})
        assert r.status_code == 202


class TestCancelamento:
    def test_cancelar_remove_job_e_arquivos(self, downloads):
        job = repositorio.criar("https://youtu.be/abc", FormatoSaida.MP4)
        pasta = downloads / job.id
        pasta.mkdir(parents=True)
        (pasta / "saida.mp4").write_text("conteudo", encoding="utf-8")

        assert cliente.delete(f"/api/jobs/{job.id}").status_code == 204
        assert repositorio.obter(job.id) is None
        assert not pasta.exists()

    def test_cancelar_job_inexistente_retorna_404(self):
        assert cliente.delete("/api/jobs/naoexiste").status_code == 404

    def test_cancelar_duas_vezes_e_idempotente_no_efeito(self):
        job = repositorio.criar("https://youtu.be/abc", FormatoSaida.MP4)

        assert cliente.delete(f"/api/jobs/{job.id}").status_code == 204
        assert cliente.delete(f"/api/jobs/{job.id}").status_code == 404


class TestEntregaDeArquivo:
    def _job_com_arquivo(self, downloads: Path, nome: str = "saida.mp4"):
        job = repositorio.criar("https://youtu.be/abc", FormatoSaida.MP4)
        pasta = downloads / job.id
        pasta.mkdir(parents=True)
        (pasta / nome).write_text("conteudo", encoding="utf-8")
        repositorio.atualizar(
            job.id,
            status=StatusJob.CONCLUIDO,
            arquivos=[
                ArquivoGerado(
                    nome=nome, formato=FormatoSaida.MP4, tamanho_bytes=8
                )
            ],
        )
        return job

    def test_arquivo_do_job_e_entregue(self, downloads):
        job = self._job_com_arquivo(downloads)

        r = cliente.get(f"/api/jobs/{job.id}/arquivos/saida.mp4")
        assert r.status_code == 200
        assert r.text == "conteudo"

    def test_job_inexistente_retorna_404(self):
        r = cliente.get("/api/jobs/naoexiste/arquivos/saida.mp4")
        assert r.status_code == 404

    def test_url_do_arquivo_vem_pronta_e_funciona(self, downloads):
        """O cliente nao monta caminho: ele segue a URL que o servidor deu.

        Quem sabe onde o arquivo mora e o servidor. Se o frontend
        concatenasse ele proprio, mudar o layout de rotas viraria
        breaking change silencioso.
        """
        job = self._job_com_arquivo(downloads)
        dados = cliente.get(f"/api/jobs/{job.id}").json()

        arquivo = dados["arquivos"][0]
        assert arquivo["nome"] == "saida.mp4"
        assert arquivo["formato"] == "mp4"
        assert arquivo["tamanho_bytes"] == 8
        assert cliente.get(arquivo["url"]).status_code == 200

    def test_url_escapa_nome_com_caracteres_especiais(self, downloads):
        """Titulos do YouTube trazem espaco, acento, '#' e '?'.

        Sem quote(), o '#' cortaria a URL e o '?' viraria query string -
        o link chegaria quebrado no navegador.
        """
        job = self._job_com_arquivo(downloads, "Ação #1 ou 2.mp4")
        dados = cliente.get(f"/api/jobs/{job.id}").json()

        url = dados["arquivos"][0]["url"]
        assert "#" not in url and " " not in url
        assert cliente.get(url).status_code == 200

    def test_arquivo_nao_listado_no_job_e_recusado(self, downloads):
        """Mesmo existindo em disco, o que o job nao produziu nao sai."""
        job = self._job_com_arquivo(downloads)
        (downloads / job.id / "outro.mp4").write_text("x", encoding="utf-8")

        r = cliente.get(f"/api/jobs/{job.id}/arquivos/outro.mp4")
        assert r.status_code == 404

    def test_arquivo_de_outro_job_nao_e_acessivel(self, downloads):
        """O endpoint global anterior permitia exatamente isso."""
        dono = self._job_com_arquivo(downloads, "privado.mp4")
        intruso = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)

        r = cliente.get(f"/api/jobs/{intruso.id}/arquivos/privado.mp4")
        assert r.status_code == 404
        assert (downloads / dono.id / "privado.mp4").exists()

    def test_containment_bloqueia_caminho_que_escapa_da_pasta(
        self, downloads, tmp_path
    ):
        """Exercita o guard de containment, nao o roteador.

        O teste anterior usava "..%2F..%2Fpyproject.toml" e recebia o 404
        do roteador do Starlette - a requisicao nunca chegava no handler,
        e o guard ficava sem cobertura. Aqui o nome consta em
        job.arquivos e o alvo existe de fato, entao a UNICA coisa capaz
        de recusar e a verificacao de containment.
        """
        alvo = tmp_path / "escape.txt"
        alvo.write_text("segredo", encoding="utf-8")

        job = repositorio.criar("https://youtu.be/abc", FormatoSaida.MP4)
        (downloads / job.id).mkdir(parents=True)
        repositorio.atualizar(
            job.id,
            arquivos=[
                ArquivoGerado(
                    nome="../../escape.txt",
                    formato=FormatoSaida.MP4,
                    tamanho_bytes=7,
                )
            ],
        )

        with pytest.raises(HTTPException) as capturado:
            asyncio.run(baixar_arquivo(job.id, "../../escape.txt"))

        assert capturado.value.status_code == 404
        assert capturado.value.detail == "Arquivo não encontrado"
        assert alvo.is_file()  # o alvo existia: quem recusou foi o guard
