"""Testes da busca nos runbooks. Usam os documentos reais de dados/docs/. Não chamam API."""
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from busca_docs import PASTA_DOCS, buscar_docs  # noqa: E402


def primeiro_arquivo(resposta):
    return resposta["resultados"][0]["arquivo"]


@pytest.mark.parametrize(
    "consulta, arquivo_esperado",
    [
        ("erro 429 retry espera limite de requisicoes", "runbook_limite_requisicoes.md"),
        ("quantas tentativas de retry posso fazer", "runbook_limite_requisicoes.md"),
        ("canary 10% rollback nota de avaliacao", "checklist_deploy_prompt.md"),
        ("quem aprova o deploy de um prompt", "checklist_deploy_prompt.md"),
        ("alerta em 80% do orcamento mensal", "politica_orcamento.md"),
        ("SEV1 tempo de resposta incidente", "severidades_incidentes.md"),
    ],
)
def test_encontra_o_documento_certo(consulta, arquivo_esperado):
    r = buscar_docs(consulta)
    assert "resultados" in r and r["resultados"], r
    assert primeiro_arquivo(r) == arquivo_esperado


def test_acento_nao_atrapalha():
    com_acento = buscar_docs("requisições 429")
    sem_acento = buscar_docs("requisicoes 429")
    assert primeiro_arquivo(com_acento) == primeiro_arquivo(sem_acento) == "runbook_limite_requisicoes.md"


def test_resultado_traz_secao_e_trecho():
    r = buscar_docs("retry espera exponencial")
    primeiro = r["resultados"][0]
    assert primeiro["secao"]
    assert len(primeiro["trecho"]) <= 820
    assert primeiro["score"] > 0


def test_k_e_limitado():
    r = buscar_docs("deploy prompt orcamento incidente", k=50)
    assert len(r["resultados"]) <= 5


def test_consulta_fora_do_assunto_nao_inventa_resultado():
    r = buscar_docs("receita de bolo de cenoura")
    assert r["resultados"] == []
    assert "mensagem" in r


def test_consulta_vazia_ou_so_stopwords():
    assert "erro" in buscar_docs("")
    assert "erro" in buscar_docs("de a o que")


def test_documentos_reais_existem():
    assert len(list(PASTA_DOCS.glob("*.md"))) == 4
