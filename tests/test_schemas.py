"""Testes dos contratos da API."""

import pytest
from pydantic import ValidationError

from app.jobs import ErroCodigo, EtapaJob, StatusJob
from app.schemas import (
    ErroAPI,
    EtapaAPI,
    PedidoDownload,
    StatusAPI,
)


def valores(literal) -> set[str]:
    """Extrai os valores declarados em um typing.Literal."""
    return set(literal.__args__)


class TestValidacaoDeUrl:
    @pytest.mark.parametrize(
        "url",
        [
            "https://www.youtube.com/watch?v=abc",
            "https://youtube.com/watch?v=abc",
            "https://m.youtube.com/watch?v=abc",
            "https://music.youtube.com/watch?v=abc",
            "https://youtu.be/abc",
            "http://youtu.be/abc",
        ],
    )
    def test_urls_do_youtube_sao_aceitas(self, url: str):
        assert PedidoDownload(url=url).url == url

    @pytest.mark.parametrize(
        "url",
        [
            # Todas estas passavam na validacao por substring e viravam
            # requisicao server-side para o host do atacante.
            "https://evil.com/?x=youtube.com",
            "https://youtube.com.attacker.net/v",
            "http://127.0.0.1/youtu.be",
            "https://notyoutube.com/xyz",
            "https://youtube.com@evil.com/video",
            "https://evil.com/youtube.com/watch",
        ],
    )
    def test_url_de_host_nao_autorizado_e_rejeitada(self, url: str):
        with pytest.raises(ValidationError, match="YouTube"):
            PedidoDownload(url=url)

    def test_url_sem_protocolo_e_rejeitada(self):
        with pytest.raises(ValidationError, match="http"):
            PedidoDownload(url="youtube.com/watch?v=abc")

    def test_protocolo_nao_http_e_rejeitado(self):
        with pytest.raises(ValidationError, match="http"):
            PedidoDownload(url="file:///etc/passwd/youtube.com")

    def test_espacos_das_bordas_sao_removidos(self):
        pedido = PedidoDownload(url="  https://youtu.be/abc  ")
        assert pedido.url == "https://youtu.be/abc"


class TestVocabularioDoContrato:
    """O contrato duplica os StrEnum do dominio de proposito.

    Estes testes existem para que a duplicacao nao apodreca: se alguem
    adicionar um estado no dominio e esquecer do contrato, falha aqui e
    nao em producao.
    """

    def test_status_cobre_o_dominio(self):
        assert valores(StatusAPI) == {s.value for s in StatusJob}

    def test_etapa_cobre_o_dominio(self):
        assert valores(EtapaAPI) == {e.value for e in EtapaJob}

    def test_erro_cobre_o_dominio(self):
        assert valores(ErroAPI) == {e.value for e in ErroCodigo}
