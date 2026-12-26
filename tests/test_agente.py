"""Testes do loop do agente com um cliente falso (roteiro de respostas). Não chamam API."""
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from agente import rodar_agente  # noqa: E402
from gerar_dados import SCHEMA  # noqa: E402


# ------------------------------------------------------------------ utilidades de teste

def resposta_texto(texto):
    msg = SimpleNamespace(content=texto, tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)],
                           usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))


def resposta_ferramenta(nome, argumentos, id_="call_1"):
    chamada = SimpleNamespace(id=id_, function=SimpleNamespace(name=nome, arguments=argumentos))
    msg = SimpleNamespace(content=None, tool_calls=[chamada])
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)],
                           usage=SimpleNamespace(prompt_tokens=20, completion_tokens=8))


class ClienteRoteirizado:
    """Imita cliente.chat.completions.create devolvendo respostas de uma lista."""

    def __init__(self, roteiro):
        self.roteiro = list(roteiro)
        self.chamadas = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.chamadas.append(kwargs)
        if not self.roteiro:
            raise AssertionError("o agente chamou o modelo mais vezes do que o roteiro prevê")
        item = self.roteiro.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class ClienteQueFalha:
    def __init__(self):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        raise RuntimeError("401 chave inválida")


@pytest.fixture
def banco(tmp_path):
    caminho = tmp_path / "teste.db"
    con = sqlite3.connect(caminho)
    con.executescript(SCHEMA)
    con.execute("INSERT INTO modelos VALUES (1,'atlas-medio','Groq','1.0',0.2,0.8,400)")
    con.execute("INSERT INTO servicos VALUES (1,'atendimento','suporte',2.0)")
    con.execute("INSERT INTO chamadas (servico_id, modelo_id, data_hora, prompt_versao, tokens_entrada,"
                " tokens_saida, latencia_ms, custo_usd, status) VALUES (1,1,'2026-11-02T09:00:00','v2',1,1,1,0,'erro_429')")
    con.commit()
    con.close()
    return caminho


# ------------------------------------------------------------------ casos

def test_resposta_direta_sem_ferramenta(banco):
    cliente = ClienteRoteirizado([resposta_texto("Olá.")])
    r = rodar_agente("oi", cliente, "m", caminho_banco=banco)
    assert r["ok"] is True
    assert r["resposta"] == "Olá."
    assert r["passos"] == 1
    assert r["trace"] == []


def test_ferramenta_calcular_e_resultado_volta_ao_modelo(banco):
    cliente = ClienteRoteirizado([
        resposta_ferramenta("calcular", json.dumps({"expressao": "12 * 7,5"})),
        resposta_texto("12 vezes 7,5 dá 90."),
    ])
    r = rodar_agente("quanto é 12 x 7,5?", cliente, "m", caminho_banco=banco)
    assert r["ok"] is True
    assert r["trace"][0]["ferramenta"] == "calcular"
    assert r["trace"][0]["resultado"] == {"resultado": 90}
    # a segunda chamada ao modelo deve trazer a mensagem de ferramenta com o resultado
    mensagens_segunda = cliente.chamadas[1]["messages"]
    assert mensagens_segunda[-1]["role"] == "tool"
    assert '"resultado": 90' in mensagens_segunda[-1]["content"]
    assert r["tokens"] == {"entrada": 30, "saida": 13}


def test_consulta_ao_banco(banco):
    cliente = ClienteRoteirizado([
        resposta_ferramenta("consultar_banco",
                            json.dumps({"sql": "SELECT status, COUNT(*) FROM chamadas GROUP BY status"})),
        resposta_texto("Há 1 erro 429."),
    ])
    r = rodar_agente("quantos 429?", cliente, "m", caminho_banco=banco)
    assert r["trace"][0]["resultado"]["linhas"] == [["erro_429", 1]]
    assert r["trace"][0]["erro"] is False


def test_argumento_invalido_volta_como_erro_e_o_loop_continua(banco):
    cliente = ClienteRoteirizado([
        resposta_ferramenta("calcular", "isto não é json"),
        resposta_texto("Não consegui calcular."),
    ])
    r = rodar_agente("conta", cliente, "m", caminho_banco=banco)
    assert r["ok"] is True
    assert r["trace"][0]["erro"] is True
    assert "JSON" in r["trace"][0]["resultado"]["erro"]


def test_ferramenta_desconhecida_volta_como_erro(banco):
    cliente = ClienteRoteirizado([
        resposta_ferramenta("apagar_tudo", "{}"),
        resposta_texto("Essa ferramenta não existe."),
    ])
    r = rodar_agente("x", cliente, "m", caminho_banco=banco)
    assert r["ok"] is True
    assert "desconhecida" in r["trace"][0]["resultado"]["erro"]


def test_escrita_no_banco_e_bloqueada_pelo_agente(banco):
    cliente = ClienteRoteirizado([
        resposta_ferramenta("consultar_banco", json.dumps({"sql": "DELETE FROM chamadas"})),
        resposta_texto("Não tenho permissão para alterar dados."),
    ])
    r = rodar_agente("apague os registros", cliente, "m", caminho_banco=banco)
    assert "erro" in r["trace"][0]["resultado"]
    con = sqlite3.connect(banco)
    assert con.execute("SELECT COUNT(*) FROM chamadas").fetchone()[0] == 1
    con.close()


def test_limite_de_passos(banco):
    roteiro = [resposta_ferramenta("calcular", '{"expressao": "1+1"}', id_=f"c{i}") for i in range(3)]
    cliente = ClienteRoteirizado(roteiro)
    r = rodar_agente("loop", cliente, "m", caminho_banco=banco, max_passos=3)
    assert r["ok"] is False
    assert r["motivo"] == "limite de passos atingido"
    assert r["passos"] == 3
    assert len(r["trace"]) == 3


def test_erro_da_api_nao_derruba_o_processo(banco):
    r = rodar_agente("x", ClienteQueFalha(), "m", caminho_banco=banco)
    assert r["ok"] is False
    assert r["motivo"] == "erro na API"
    assert "401" in r["erro"]


class Erro429(Exception):
    status_code = 429


def test_429_e_repetido_e_depois_funciona(banco):
    cliente = ClienteRoteirizado([Erro429("limite"), Erro429("limite"), resposta_texto("ok")])
    r = rodar_agente("x", cliente, "m", caminho_banco=banco, esperas=(0, 0, 0))
    assert r["ok"] is True
    assert len(cliente.chamadas) == 3


def test_429_esgota_as_tentativas(banco):
    cliente = ClienteRoteirizado([Erro429("limite")] * 4)
    r = rodar_agente("x", cliente, "m", caminho_banco=banco, esperas=(0, 0, 0))
    assert r["ok"] is False
    assert r["motivo"] == "erro na API"
    assert len(cliente.chamadas) == 4
