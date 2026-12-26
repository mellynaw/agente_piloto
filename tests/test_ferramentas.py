"""Testes das ferramentas. Não chamam nenhuma API.

Usam um banco temporário pequeno, criado com o mesmo schema do gerador de dados.
"""
import sqlite3
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from ferramentas import calcular, consultar_banco, definicoes  # noqa: E402
from gerar_dados import SCHEMA  # noqa: E402


@pytest.fixture
def banco(tmp_path):
    caminho = tmp_path / "teste.db"
    con = sqlite3.connect(caminho)
    con.executescript(SCHEMA)
    con.execute("INSERT INTO modelos VALUES (1,'atlas-medio','Groq','1.0',0.2,0.8,400)")
    con.execute("INSERT INTO servicos VALUES (1,'atendimento','suporte',2.0)")
    for i in range(1, 6):
        con.execute(
            "INSERT INTO chamadas (servico_id, modelo_id, data_hora, prompt_versao, tokens_entrada,"
            " tokens_saida, latencia_ms, custo_usd, status) VALUES (1,1,'2026-11-0%d T09:00:00','v3',100,50,400,0.00003,'ok')"
            % i
        )
    con.commit()
    con.close()
    return caminho


# ------------------------------------------------------------------ calcular

@pytest.mark.parametrize(
    "expressao, esperado",
    [
        ("12 * 7,5", 90),
        ("2 ** 10", 1024),
        ("7 // 2", 3),
        ("7 % 4", 3),
        ("-(3 + 4) * 2", -14),
        ("10 / 4", 2.5),
    ],
)
def test_calcular_expressoes_validas(expressao, esperado):
    assert calcular(expressao) == {"resultado": esperado}


@pytest.mark.parametrize(
    "expressao",
    [
        "__import__('os').system('ls')",
        "open('x')",
        "1 / 0",
        "2 ** 1000",
        "abc",
        "",
        "'texto'",
        "1 +",
        "x" * 300,
    ],
)
def test_calcular_recusa_entradas_perigosas_ou_invalidas(expressao):
    resposta = calcular(expressao)
    assert "erro" in resposta
    assert "resultado" not in resposta


# ------------------------------------------------------------------ consultar_banco

def test_consulta_simples(banco):
    r = consultar_banco("SELECT nome, versao FROM modelos", caminho=banco)
    assert r["colunas"] == ["nome", "versao"]
    assert r["linhas"] == [["atlas-medio", "1.0"]]
    assert r["truncado"] is False


def test_join_entre_tabelas_permitidas(banco):
    r = consultar_banco(
        "SELECT s.nome, COUNT(*) FROM chamadas c JOIN servicos s ON s.id = c.servico_id GROUP BY s.nome",
        caminho=banco,
    )
    assert r["linhas"] == [["atendimento", 5]]


def test_limite_e_truncado(banco):
    r = consultar_banco("SELECT id FROM chamadas", limite=2, caminho=banco)
    assert r["n_linhas"] == 2
    assert r["truncado"] is True


def test_limite_maximo_respeitado(banco):
    r = consultar_banco("SELECT id FROM chamadas", limite=10_000, caminho=banco)
    assert r["n_linhas"] == 5
    assert r["truncado"] is False


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM chamadas",
        "UPDATE chamadas SET custo_usd = 0",
        "INSERT INTO modelos VALUES (2,'x','y','1',0,0,0)",
        "DROP TABLE chamadas",
        "PRAGMA table_info(chamadas)",
        "ATTACH 'outro.db' AS o",
        "SELECT 1; DELETE FROM chamadas",
        "WITH x AS (SELECT 1) DELETE FROM chamadas",
    ],
)
def test_escrita_e_comandos_bloqueados(banco, sql):
    r = consultar_banco(sql, caminho=banco)
    assert "erro" in r
    con = sqlite3.connect(banco)
    assert con.execute("SELECT COUNT(*) FROM chamadas").fetchone()[0] == 5
    con.close()


def test_tabela_fora_da_allowlist(banco):
    r = consultar_banco("SELECT name FROM sqlite_master", caminho=banco)
    assert "erro" in r


def test_erro_de_coluna_volta_como_erro(banco):
    r = consultar_banco("SELECT coluna_que_nao_existe FROM chamadas", caminho=banco)
    assert "erro" in r


def test_consulta_vazia(banco):
    assert "erro" in consultar_banco("   ", caminho=banco)


def test_schema_lista_valores_reais_de_status(banco):
    from ferramentas import schema_banco
    texto = schema_banco(banco)
    assert "valores de chamadas.status:" in texto
    assert "'ok'" in texto  # valor presente no banco de teste


def test_definicoes_tem_as_duas_ferramentas(banco):
    nomes = [d["function"]["name"] for d in definicoes(banco)]
    assert nomes == ["buscar_artigos", "buscar_docs", "consultar_banco", "calcular"]
    por_nome = {d["function"]["name"]: d for d in definicoes(banco)}
    assert "chamadas(" in por_nome["consultar_banco"]["function"]["description"]
