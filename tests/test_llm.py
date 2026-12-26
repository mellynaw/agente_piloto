"""Testes do carregamento de .env e da troca de provedor. Não chamam API."""
import os
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import llm  # noqa: E402


def test_carrega_chave_do_env(tmp_path, monkeypatch):
    monkeypatch.delenv("CHAVE_TESTE_X", raising=False)
    arq = tmp_path / ".env"
    arq.write_text('# comentário\nCHAVE_TESTE_X="valor-secreto"\n', encoding="utf-8")
    llm.carregar_env(arq)
    assert os.environ["CHAVE_TESTE_X"] == "valor-secreto"
    monkeypatch.delenv("CHAVE_TESTE_X", raising=False)


def test_linha_sem_valor_nao_define_a_variavel(tmp_path, monkeypatch):
    monkeypatch.delenv("CHAVE_TESTE_Y", raising=False)
    arq = tmp_path / ".env"
    arq.write_text("CHAVE_TESTE_Y=\n", encoding="utf-8")
    llm.carregar_env(arq)
    assert "CHAVE_TESTE_Y" not in os.environ


def test_variavel_ja_definida_nao_e_sobrescrita(tmp_path, monkeypatch):
    monkeypatch.setenv("CHAVE_TESTE_Z", "do-shell")
    arq = tmp_path / ".env"
    arq.write_text("CHAVE_TESTE_Z=do-arquivo\n", encoding="utf-8")
    llm.carregar_env(arq)
    assert os.environ["CHAVE_TESTE_Z"] == "do-shell"


def test_arquivo_inexistente_nao_quebra(tmp_path):
    llm.carregar_env(tmp_path / "nao_existe.env")


def test_troca_de_provedor_por_variavel_de_ambiente(monkeypatch):
    monkeypatch.setenv("AGENTE_PROVEDOR", "deepseek")
    monkeypatch.delenv("AGENTE_MODELO", raising=False)
    cfg = llm.carregar_config()
    assert cfg.provedor == "deepseek"
    assert cfg.env_chave == "DEEPSEEK_API_KEY"


def test_provedor_inexistente_falha_com_mensagem(monkeypatch):
    monkeypatch.setenv("AGENTE_PROVEDOR", "nao_existe")
    with pytest.raises(ValueError, match="nao_existe"):
        llm.carregar_config()
