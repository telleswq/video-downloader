"""Testes do downloader.

Nenhum teste toca a rede ou executa ffmpeg de verdade. A suite precisa
rodar em CI, offline, em segundos.
"""

import subprocess

import pytest

from app.config import config
from app.downloader import (
    ErroDownload,
    processar,
    rodar_ffmpeg,
    sanitizar_nome,
)
from app.jobs import FormatoSaida, StatusJob, repositorio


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

    def test_nome_vazio_vira_fallback(self):
        assert sanitizar_nome("///???") == "video"

    def test_preserva_acentos(self):
        assert sanitizar_nome("Ação e Emoção") == "Ação e Emoção"


class TestRodarFfmpeg:
    def test_sucesso_nao_levanta(self, monkeypatch):
        def falso_run(*args, **kwargs):
            return subprocess.CompletedProcess(args, 0, "", "")

        monkeypatch.setattr(subprocess, "run", falso_run)
        rodar_ffmpeg(["-i", "entrada.mp4", "saida.mp3"])

    def test_codigo_de_erro_levanta_com_stderr(self, monkeypatch):
        def falso_run(*args, **kwargs):
            return subprocess.CompletedProcess(
                args, 1, "", "Invalid data found"
            )

        monkeypatch.setattr(subprocess, "run", falso_run)
        with pytest.raises(ErroDownload, match="Invalid data found"):
            rodar_ffmpeg(["-i", "x"])

    def test_timeout_vira_erro_legivel(self, monkeypatch):
        def falso_run(*args, **kwargs):
            raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=1)

        monkeypatch.setattr(subprocess, "run", falso_run)
        with pytest.raises(ErroDownload, match="excedeu"):
            rodar_ffmpeg(["-i", "x"])

    def test_binario_ausente_vira_erro_legivel(self, monkeypatch):
        def falso_run(*args, **kwargs):
            raise FileNotFoundError

        monkeypatch.setattr(subprocess, "run", falso_run)
        with pytest.raises(ErroDownload, match="PATH"):
            rodar_ffmpeg(["-i", "x"])


class TestProcessar:
    def test_ffmpeg_ausente_marca_job_como_erro(self, monkeypatch):
        monkeypatch.setattr("app.downloader.shutil.which", lambda _: None)

        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP4)
        processar(job.id, job.url, job.formato)

        atualizado = repositorio.obter(job.id)
        assert atualizado.status is StatusJob.ERRO
        assert "ffmpeg" in atualizado.erro

    def test_falha_inesperada_nao_propaga_excecao(self, monkeypatch):
        monkeypatch.setattr("app.downloader.shutil.which", lambda _: "/ffmpeg")

        def explode(*args, **kwargs):
            raise ValueError("boom")

        monkeypatch.setattr("app.downloader.YouTube", explode)

        job = repositorio.criar("https://youtu.be/x", FormatoSaida.MP3)
        processar(job.id, job.url, job.formato)

        atualizado = repositorio.obter(job.id)
        assert atualizado.status is StatusJob.ERRO
        assert "ValueError" in atualizado.erro
