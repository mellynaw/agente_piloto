"""Testes da busca na arXiv. Não usam rede: a resposta vem de um XML de exemplo escrito à mão,
com a mesma estrutura Atom que a documentação descreve."""
import sys
from pathlib import Path
from unittest import mock

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import buscar_artigos as ba  # noqa: E402

FEED_EXEMPLO = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/"
      xmlns:arxiv="http://arxiv.org/schemas/atom">
  <opensearch:totalResults>1</opensearch:totalResults>
  <entry>
    <id>http://arxiv.org/abs/2401.00001v1</id>
    <published>2024-01-01T00:00:00Z</published>
    <title>Exemplo de   artigo sobre
      agentes com ferramentas</title>
    <summary>Resumo de exemplo. Descreve um agente que usa ferramentas para responder perguntas.</summary>
    <author><name>Autora Exemplo</name></author>
    <author><name>Autor Exemplo</name></author>
  </entry>
</feed>
"""

FEED_ERRO = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/api/errors#incorrect_id_format</id>
    <title>Error</title>
    <summary>incorrect id format for 1234.12345</summary>
  </entry>
</feed>
"""

FEED_VAZIO = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"></feed>
"""


def test_montar_url_codifica_a_consulta():
    url = ba.montar_url("agentes  com ferramentas", 3)
    assert url.startswith(ba.ENDPOINT + "?")
    assert "search_query=all%3Aagentes+com+ferramentas" in url
    assert "max_results=3" in url


def test_interpreta_entradas_do_feed():
    r = ba.interpretar_feed(FEED_EXEMPLO)
    assert len(r["artigos"]) == 1
    artigo = r["artigos"][0]
    assert artigo["titulo"] == "Exemplo de artigo sobre agentes com ferramentas"
    assert artigo["autores"] == ["Autora Exemplo", "Autor Exemplo"]
    assert artigo["publicado"] == "2024-01-01"
    assert artigo["url"] == "http://arxiv.org/abs/2401.00001v1"


def test_erro_da_api_vem_como_erro():
    r = ba.interpretar_feed(FEED_ERRO)
    assert "erro" in r


def test_xml_invalido_vira_erro():
    assert "erro" in ba.interpretar_feed("<feed>")


def test_feed_sem_entradas_nao_e_erro():
    assert ba.interpretar_feed(FEED_VAZIO) == {"artigos": []}


def test_consulta_vazia():
    assert "erro" in ba.buscar_artigos("   ")


def test_k_e_limitado_no_maximo():
    with mock.patch.object(ba, "_respeitar_intervalo"), \
            mock.patch("buscar_artigos.urllib.request.urlopen") as abrir:
        abrir.return_value.__enter__.return_value.read.return_value = FEED_EXEMPLO.encode()
        ba.buscar_artigos("agentes", k=50)
        url = abrir.call_args[0][0]
        assert "max_results=5" in url


def test_falha_de_rede_nao_quebra():
    import urllib.error
    with mock.patch.object(ba, "_respeitar_intervalo"), \
            mock.patch("buscar_artigos.urllib.request.urlopen",
                       side_effect=urllib.error.URLError("sem conexão")):
        r = ba.buscar_artigos("agentes")
        assert "erro" in r and "rede" in r["erro"]


def test_intervalo_minimo_entre_chamadas():
    ba._ultima_chamada = 0.0
    with mock.patch("buscar_artigos.time.sleep") as dormir, \
            mock.patch("buscar_artigos.time.monotonic", return_value=100.0):
        ba._ultima_chamada = 99.5  # chamada há 0,5 s
        ba._respeitar_intervalo()
        esperado = ba.INTERVALO_MINIMO_S - 0.5
        dormir.assert_called_once()
        assert abs(dormir.call_args[0][0] - esperado) < 1e-9
