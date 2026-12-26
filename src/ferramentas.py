"""Ferramentas do agente: consultar_banco e calcular.

Cada ferramenta recebe argumentos simples e devolve um dicionário. Erros também voltam como
dicionário ({"erro": ...}), para o modelo poder corrigir a chamada em vez de quebrar o loop.

consultar_banco é somente leitura por três camadas, independentes uma da outra:
  1. o banco é aberto em modo ro (sqlite URI mode=ro);
  2. um autorizador do SQLite libera só SELECT sobre as tabelas da allowlist;
  3. o resultado é cortado em `limite` linhas.
"""
from __future__ import annotations

import ast
import operator
import sqlite3
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BANCO_PADRAO = RAIZ / "dados" / "plataforma.db"

TABELAS_PERMITIDAS = frozenset(
    {"modelos", "servicos", "chamadas", "deploys", "avaliacoes", "incidentes"}
)
LIMITE_PADRAO = 100
LIMITE_MAXIMO = 500
TEMPO_MAXIMO_S = 2.0
TAMANHO_MAXIMO_SQL = 2000


# --------------------------------------------------------------------------- consultar_banco

def _autorizador(acao, arg1, arg2, nome_bd, gatilho):
    """Libera só leitura das tabelas da allowlist. Qualquer outra ação é negada."""
    if acao == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if acao == sqlite3.SQLITE_READ:
        if arg1 in TABELAS_PERMITIDAS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    if acao in (sqlite3.SQLITE_FUNCTION,):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


MAX_VALORES_LISTADOS = 12

COMENTARIOS_COLUNAS = {
    ("chamadas", "hora"): "hora do dia da chamada (0 a 23)",
    ("chamadas", "dia_util"): "1 = segunda a sexta-feira, 0 = fim de semana",
    ("chamadas", "em_horario_pico"): (
        "1 = dia útil entre 9h e 11h (horário de pico), 0 = fora do pico. "
        "Para 'fora do pico' use em_horario_pico = 0; não monte essa condição a partir de hora e dia_util"
    ),
}


def schema_banco(caminho: Path = BANCO_PADRAO) -> str:
    """Texto com tabelas, colunas e os valores existentes nas colunas de texto com poucos valores.

    Listar os valores reais (ex.: status 'erro_429') evita que o modelo filtre por um valor
    inventado e receba zero sem perceber.
    """
    con = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    try:
        linhas = []
        for tabela in sorted(TABELAS_PERMITIDAS):
            colunas = con.execute(f"PRAGMA table_info({tabela})").fetchall()
            descr = ", ".join(f"{c[1]} {c[2]}" for c in colunas)
            linhas.append(f"{tabela}({descr})")
            for c in colunas:
                comentario = COMENTARIOS_COLUNAS.get((tabela, c[1]))
                if comentario:
                    linhas.append(f"  {tabela}.{c[1]}: {comentario}")
                if c[2].upper() != "TEXT":
                    continue
                valores = [v[0] for v in con.execute(
                    f"SELECT DISTINCT {c[1]} FROM {tabela} WHERE {c[1]} IS NOT NULL "
                    f"ORDER BY 1 LIMIT ?", (MAX_VALORES_LISTADOS + 1,)).fetchall()]
                if 0 < len(valores) <= MAX_VALORES_LISTADOS:
                    lista = ", ".join(f"'{v}'" for v in valores)
                    linhas.append(f"  valores de {tabela}.{c[1]}: {lista}")
        return "\n".join(linhas)
    finally:
        con.close()


def consultar_banco(
    sql: str,
    limite: int = LIMITE_PADRAO,
    caminho: Path = BANCO_PADRAO,
) -> dict:
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql:
        return {"erro": "consulta vazia"}
    if len(sql) > TAMANHO_MAXIMO_SQL:
        return {"erro": f"consulta maior que {TAMANHO_MAXIMO_SQL} caracteres"}
    if ";" in sql:
        return {"erro": "envie uma única instrução, sem ';' no meio"}
    if not sql.lower().startswith("select"):
        return {"erro": "só são permitidas consultas SELECT"}

    limite = max(1, min(int(limite or LIMITE_PADRAO), LIMITE_MAXIMO))

    try:
        con = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    except sqlite3.Error as e:
        return {"erro": f"não foi possível abrir o banco: {e}"}

    try:
        con.set_authorizer(_autorizador)
        fim = time.monotonic() + TEMPO_MAXIMO_S
        con.set_progress_handler(lambda: 1 if time.monotonic() > fim else 0, 10000)

        cur = con.execute(sql)
        colunas = [d[0] for d in cur.description or []]
        linhas = cur.fetchmany(limite + 1)
        truncado = len(linhas) > limite
        linhas = linhas[:limite]
        return {
            "colunas": colunas,
            "linhas": [list(l) for l in linhas],
            "n_linhas": len(linhas),
            "truncado": truncado,
        }
    except sqlite3.Error as e:
        mensagem = str(e)
        if "interrupted" in mensagem:
            mensagem = f"consulta cancelada após {TEMPO_MAXIMO_S:.0f} s"
        return {"erro": mensagem}
    finally:
        con.close()


# --------------------------------------------------------------------------- calcular

_OPERADORES = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARIOS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
EXPOENTE_MAXIMO = 100


def _avaliar(no):
    if isinstance(no, ast.Expression):
        return _avaliar(no.body)
    if isinstance(no, ast.Constant) and isinstance(no.value, (int, float)) and not isinstance(no.value, bool):
        return no.value
    if isinstance(no, ast.UnaryOp) and type(no.op) in _UNARIOS:
        return _UNARIOS[type(no.op)](_avaliar(no.operand))
    if isinstance(no, ast.BinOp) and type(no.op) in _OPERADORES:
        esq, dir_ = _avaliar(no.left), _avaliar(no.right)
        if isinstance(no.op, ast.Pow) and abs(dir_) > EXPOENTE_MAXIMO:
            raise ValueError(f"expoente acima de {EXPOENTE_MAXIMO}")
        return _OPERADORES[type(no.op)](esq, dir_)
    raise ValueError("expressão não permitida: use números e os operadores + - * / // % **")


def calcular(expressao: str) -> dict:
    texto = (expressao or "").strip().replace(",", ".")
    if not texto:
        return {"erro": "expressão vazia"}
    if len(texto) > 200:
        return {"erro": "expressão longa demais"}
    try:
        arvore = ast.parse(texto, mode="eval")
        resultado = _avaliar(arvore)
    except ZeroDivisionError:
        return {"erro": "divisão por zero"}
    except (ValueError, SyntaxError, TypeError, OverflowError) as e:
        return {"erro": str(e) or "expressão inválida"}
    if isinstance(resultado, float) and resultado.is_integer():
        resultado = int(resultado)
    return {"resultado": resultado}


# --------------------------------------------------------------------------- definições para o modelo

def definicoes(caminho: Path = BANCO_PADRAO) -> list[dict]:
    """Definições no formato de function calling (compatível com a interface da OpenAI)."""
    return [
        {
            "type": "function",
            "function": {
                "name": "buscar_artigos",
                "description": (
                    "Busca artigos científicos na arXiv pelo assunto (texto livre, em inglês "
                    "rende mais resultados). Devolve título, autores, data, resumo e link. "
                    "Use para perguntas sobre pesquisa recente, não sobre a operação da plataforma."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "consulta": {"type": "string", "description": "Termos do assunto"},
                        "k": {"type": "integer", "description": "Número de artigos (1 a 5, padrão 3)"},
                    },
                    "required": ["consulta"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "buscar_docs",
                "description": (
                    "Busca nos runbooks e políticas de operação (limite de requisições, orçamento, "
                    "checklist de deploy de prompt, severidades de incidente). Devolve trechos com o "
                    "arquivo e a seção de origem. Use para perguntas sobre procedimentos e regras."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "consulta": {"type": "string", "description": "Termos do assunto, em português"},
                        "k": {"type": "integer", "description": "Número de trechos (1 a 5, padrão 3)"},
                    },
                    "required": ["consulta"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "consultar_banco",
                "description": (
                    "Consulta somente leitura no banco da plataforma de modelos. Use uma única "
                    "instrução SELECT. Tabelas e colunas:\n" + schema_banco(caminho) +
                    "\nO resultado vem com no máximo 500 linhas."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "sql": {"type": "string", "description": "Uma instrução SELECT"},
                        "limite": {"type": "integer", "description": "Máximo de linhas (padrão 100)"},
                    },
                    "required": ["sql"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "calcular",
                "description": (
                    "Calcula uma expressão aritmética com números e os operadores + - * / // % **. "
                    "Use para qualquer conta, em vez de calcular de cabeça."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "expressao": {"type": "string", "description": "Ex.: '12 * 7.5'"}
                    },
                    "required": ["expressao"],
                    "additionalProperties": False,
                },
            },
        },
    ]
