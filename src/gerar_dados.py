"""Gera os dados sintéticos da plataforma fictícia de modelos (determinístico, semente fixa).

Uso (a partir de agente_piloto/):
    python3 src/gerar_dados.py

Gera dados/plataforma.db. Todos os valores são inventados: preços, nomes de modelos,
nomes de aprovadores e incidentes. Os padrões embutidos são intencionais, e as perguntas de
avaliação dependem deles:
  - atlas-medio tem muitos erros 429 em dias úteis entre 9h e 11h;
  - o prompt v3 do atendimento (de 3/11 a 10/11) piora a nota de avaliação e os erros de
    ferramenta, e foi revertido para a v2 em 10/11;
  - o copiloto_vendas estoura o orçamento em dezembro, por aumento de tokens.
"""
from __future__ import annotations

import random
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

SEMENTE = 42
RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "dados" / "plataforma.db"
INICIO = date(2026, 7, 1)
FIM = date(2026, 12, 24)
N_CHAMADAS = 60000  # amostra: o orçamento de cada serviço é proporcional a este volume

# nome, provedor, versão, preço entrada (US$/M tokens), preço saída (US$/M tokens), latência base (ms)
MODELOS = [
    ("atlas-grande", "Groq", "1.0", 0.60, 2.40, 900),
    ("atlas-medio", "Groq", "1.0", 0.20, 0.80, 400),
    ("atlas-pequeno", "DeepSeek", "1.0", 0.07, 0.30, 250),
    ("local-7b", "Local", "1.0", 0.00, 0.00, 1200),
]
MODELO_POR_NOME = {m[0]: m for m in MODELOS}

# nome, equipe, orçamento mensal (US$), modelo principal, peso no volume de chamadas
SERVICOS = [
    ("atendimento", "suporte", 2.0, "atlas-medio", 0.30),
    ("triagem_documentos", "operacoes", 0.6, "atlas-pequeno", 0.20),
    ("resumo_reunioes", "produtividade", 0.3, "atlas-pequeno", 0.12),
    ("busca_interna", "conhecimento", 2.0, "atlas-medio", 0.18),
    ("copiloto_vendas", "comercial", 2.5, "atlas-grande", 0.12),
    ("classificacao_tickets", "suporte", 0.1, "local-7b", 0.08),
]

# Linha do tempo de versões de prompt por serviço: (a partir de, versão)
LINHA_PROMPT = {
    "atendimento": [(INICIO, "v1"), (date(2026, 9, 15), "v2"), (date(2026, 11, 3), "v3"), (date(2026, 11, 10), "v2")],
    "copiloto_vendas": [(INICIO, "v1"), (date(2026, 10, 1), "v2")],
}

# Peso de cada hora do dia no volume de chamadas (mais movimento entre 8h e 18h)
PESO_HORA = [1] * 8 + [4] * 11 + [1] * 5

CAUSAS = [
    "timeout do provedor sem retry",
    "fila de requisições saturada",
    "prompt longo acima do limite de contexto",
    "falha ao atualizar índice de busca",
    "credencial expirada em integração",
    "custo acima do orçamento sem alerta",
    "erro de parsing de saída estruturada",
]

SCHEMA = """
CREATE TABLE modelos (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    provedor TEXT NOT NULL,
    versao TEXT NOT NULL,
    preco_entrada_mtok REAL NOT NULL,
    preco_saida_mtok REAL NOT NULL,
    latencia_base_ms INTEGER NOT NULL
);
CREATE TABLE servicos (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    equipe TEXT NOT NULL,
    orcamento_mensal_usd REAL NOT NULL
);
CREATE TABLE chamadas (
    id INTEGER PRIMARY KEY,
    servico_id INTEGER NOT NULL REFERENCES servicos(id),
    modelo_id INTEGER NOT NULL REFERENCES modelos(id),
    data_hora TEXT NOT NULL,
    prompt_versao TEXT NOT NULL,
    tokens_entrada INTEGER NOT NULL,
    tokens_saida INTEGER NOT NULL,
    latencia_ms INTEGER NOT NULL,
    custo_usd REAL NOT NULL,
    status TEXT NOT NULL,
    hora INTEGER NOT NULL DEFAULT 0,
    dia_util INTEGER NOT NULL DEFAULT 0,
    em_horario_pico INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE deploys (
    id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,
    servico_id INTEGER NOT NULL REFERENCES servicos(id),
    modelo_id INTEGER NOT NULL REFERENCES modelos(id),
    prompt_versao TEXT NOT NULL,
    status TEXT NOT NULL,
    aprovado_por TEXT NOT NULL
);
CREATE TABLE avaliacoes (
    id INTEGER PRIMARY KEY,
    servico_id INTEGER NOT NULL REFERENCES servicos(id),
    prompt_versao TEXT NOT NULL,
    data TEXT NOT NULL,
    nota REAL NOT NULL,
    perguntas INTEGER NOT NULL
);
CREATE TABLE incidentes (
    id INTEGER PRIMARY KEY,
    servico_id INTEGER NOT NULL REFERENCES servicos(id),
    inicio TEXT NOT NULL,
    fim TEXT NOT NULL,
    severidade TEXT NOT NULL,
    causa TEXT NOT NULL,
    horas_ate_resolver REAL NOT NULL
);
"""


def versao_prompt(servico: str, dia: date) -> str:
    versao = "v1"
    for desde, v in LINHA_PROMPT.get(servico, [(INICIO, "v1")]):
        if dia >= desde:
            versao = v
    return versao


def gerar_chamadas(rng: random.Random, servicos_ids: dict, modelos_ids: dict) -> list:
    dias = (FIM - INICIO).days + 1
    pesos = [s[4] for s in SERVICOS]
    linhas = []
    for _ in range(N_CHAMADAS):
        dia = INICIO + timedelta(days=rng.randrange(dias))
        servico = rng.choices(SERVICOS, weights=pesos)[0]
        nome_servico = servico[0]

        modelo_nome = servico[3] if rng.random() < 0.85 else "atlas-pequeno"
        modelo = MODELO_POR_NOME[modelo_nome]

        hora = rng.choices(range(24), weights=PESO_HORA)[0]
        ts = datetime(dia.year, dia.month, dia.day, hora, rng.randrange(60), rng.randrange(60))
        util = dia.weekday() < 5
        versao = versao_prompt(nome_servico, dia)

        if nome_servico == "busca_interna":
            entrada = rng.randint(1500, 6000)
        else:
            entrada = rng.randint(150, 2500)
        saida = rng.randint(40, 700)
        if nome_servico == "copiloto_vendas" and dia >= date(2026, 12, 1):
            entrada = int(entrada * 2.5)
            saida = int(saida * 2)

        # Probabilidades de erro
        p429 = 0.02
        if modelo_nome == "atlas-medio" and util and 9 <= hora <= 11:
            p429 = 0.25
        p_ferr = 0.08 if versao == "v3" else 0.01
        r = rng.random()
        if r < p429:
            status = "erro_429"
        elif r < p429 + 0.005:
            status = "timeout"
        elif r < p429 + 0.005 + p_ferr:
            status = "erro_ferramenta"
        else:
            status = "ok"

        if status == "erro_429":
            entrada, saida, custo, lat = 0, 0, 0.0, 200
        elif status == "timeout":
            entrada, saida, custo, lat = entrada, 0, 0.0, 30000
        else:
            custo = (entrada * modelo[3] + saida * modelo[4]) / 1_000_000
            lat = int(modelo[5] * (1 + entrada / 3000) * rng.uniform(0.7, 1.5))

        pico = 1 if (util and 9 <= hora <= 11) else 0
        linhas.append((
            servicos_ids[nome_servico], modelos_ids[modelo_nome], ts.isoformat(timespec="seconds"),
            versao, entrada, saida, lat, round(custo, 6), status,
            hora, 1 if util else 0, pico,
        ))
    linhas.sort(key=lambda x: x[2])
    return linhas


def gerar_deploys(modelos_ids: dict, servicos_ids: dict) -> list:
    linhas = []
    for nome, _equipe, _orc, modelo_nome, _peso in SERVICOS:
        for desde, versao in LINHA_PROMPT.get(nome, [(INICIO, "v1")]):
            linhas.append((desde.isoformat(), servicos_ids[nome], modelos_ids[modelo_nome],
                           versao, "ok", "eng_ia_01"))
    # Reversão do prompt v3 do atendimento
    linhas.append(("2026-11-10", servicos_ids["atendimento"], modelos_ids["atlas-medio"],
                   "v3", "rollback", "eng_ia_02"))
    linhas.sort()
    return linhas


def gerar_avaliacoes(rng: random.Random, servicos_ids: dict) -> list:
    linhas = []
    data_av = INICIO
    while data_av <= FIM:
        for nome, *_ in SERVICOS:
            versao = versao_prompt(nome, data_av)
            if nome == "atendimento":
                base = {"v1": 78, "v2": 84, "v3": 71}[versao]
            else:
                base = 80
            nota = round(base + rng.uniform(-2.5, 2.5), 1)
            linhas.append((servicos_ids[nome], versao, data_av.isoformat(), nota, 40))
        data_av += timedelta(days=3)
    return linhas


def gerar_incidentes(rng: random.Random, servicos_ids: dict) -> list:
    linhas = [
        (servicos_ids["atendimento"], "2026-11-03T14:00:00", "2026-11-03T20:00:00", "SEV2",
         "regressão de qualidade após deploy do prompt v3", 6.0),
        (servicos_ids["busca_interna"], "2026-10-14T10:00:00", "2026-10-14T10:45:00", "SEV3",
         "limite de requisições por minuto do provedor (429) em horário de pico", 0.75),
    ]
    dias = (FIM - INICIO).days + 1
    for _ in range(15):
        dia = INICIO + timedelta(days=rng.randrange(dias))
        inicio = datetime(dia.year, dia.month, dia.day, rng.randrange(24), rng.randrange(60))
        horas = round(rng.uniform(0.25, 8.0), 2)
        fim = inicio + timedelta(hours=horas)
        nome = rng.choice(SERVICOS)[0]
        linhas.append((servicos_ids[nome], inicio.isoformat(timespec="seconds"),
                       fim.isoformat(timespec="seconds"), rng.choice(["SEV3", "SEV3", "SEV2", "SEV1"]),
                       rng.choice(CAUSAS), horas))
    linhas.sort(key=lambda x: x[1])
    return linhas


def main() -> None:
    rng = random.Random(SEMENTE)
    BANCO.parent.mkdir(parents=True, exist_ok=True)
    if BANCO.exists():
        BANCO.unlink()

    con = sqlite3.connect(BANCO)
    con.executescript(SCHEMA)

    con.executemany("INSERT INTO modelos VALUES (?,?,?,?,?,?,?)",
                    [(i + 1, *m) for i, m in enumerate(MODELOS)])
    con.executemany("INSERT INTO servicos VALUES (?,?,?,?)",
                    [(i + 1, s[0], s[1], s[2]) for i, s in enumerate(SERVICOS)])

    modelos_ids = {m[0]: i + 1 for i, m in enumerate(MODELOS)}
    servicos_ids = {s[0]: i + 1 for i, s in enumerate(SERVICOS)}

    con.executemany("INSERT INTO chamadas (servico_id, modelo_id, data_hora, prompt_versao, "
                    "tokens_entrada, tokens_saida, latencia_ms, custo_usd, status, "
                    "hora, dia_util, em_horario_pico) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    gerar_chamadas(rng, servicos_ids, modelos_ids))
    con.executemany("INSERT INTO deploys (data, servico_id, modelo_id, prompt_versao, status, "
                    "aprovado_por) VALUES (?,?,?,?,?,?)",
                    gerar_deploys(modelos_ids, servicos_ids))
    con.executemany("INSERT INTO avaliacoes (servico_id, prompt_versao, data, nota, perguntas) "
                    "VALUES (?,?,?,?,?)",
                    gerar_avaliacoes(rng, servicos_ids))
    con.executemany("INSERT INTO incidentes (servico_id, inicio, fim, severidade, causa, "
                    "horas_ate_resolver) VALUES (?,?,?,?,?,?)",
                    gerar_incidentes(rng, servicos_ids))
    con.commit()

    for tabela in ("modelos", "servicos", "chamadas", "deploys", "avaliacoes", "incidentes"):
        n = con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]
        print(f"{tabela}: {n} linhas")
    con.close()
    print(f"Banco gerado em {BANCO}")


if __name__ == "__main__":
    main()
