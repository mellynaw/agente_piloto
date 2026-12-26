"""Busca nos runbooks (dados/docs/*.md) com BM25, sem API e sem dependências.

Decisão: os documentos são poucos e curtos, então uma busca lexical (BM25) é suficiente, não
depende de chave nem de modelo de embeddings, e é determinística para testar. Se o acervo
crescer ou a busca por sinônimos fizer falta, a troca por embeddings fica restrita a este módulo.

Cada documento é dividido em seções pelos títulos "## ". Cada seção vira um trecho, com o nome
do arquivo e o título da seção para a citação.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PASTA_DOCS = RAIZ / "dados" / "docs"

K1 = 1.5
B = 0.75
TAMANHO_TRECHO = 800
K_PADRAO = 3
K_MAXIMO = 5

_STOPWORDS_BRUTAS = {
    "a", "o", "as", "os", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas",
    "um", "uma", "e", "ou", "para", "por", "com", "que", "se", "ao", "aos", "é", "ser",
    "como", "quando", "sem", "mais", "ele", "ela", "isso", "esta", "este", "pelo", "pela",
}


def _normalizar(texto: str) -> str:
    """Minúsculas e sem acentos: 'requisições' vira 'requisicoes'."""
    decomposto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn")


STOPWORDS = {_normalizar(p) for p in _STOPWORDS_BRUTAS}


def _tokens(texto: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", _normalizar(texto))
            if len(t) > 1 and t not in STOPWORDS]


def _secoes(caminho: Path) -> list[tuple[str, str]]:
    """Divide um arquivo em (título da seção, texto). Texto antes do primeiro '## ' vira 'Introdução'."""
    atual_titulo = "Introdução"
    atual_linhas: list[str] = []
    saida: list[tuple[str, str]] = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        if linha.startswith("## "):
            if "".join(atual_linhas).strip():
                saida.append((atual_titulo, "\n".join(atual_linhas).strip()))
            atual_titulo = linha[3:].strip()
            atual_linhas = []
        else:
            atual_linhas.append(linha)
    if "".join(atual_linhas).strip():
        saida.append((atual_titulo, "\n".join(atual_linhas).strip()))
    return saida


def _carregar_trechos(pasta: Path) -> list[dict]:
    trechos = []
    for arquivo in sorted(pasta.glob("*.md")):
        for titulo, texto in _secoes(arquivo):
            trechos.append({
                "arquivo": arquivo.name,
                "secao": titulo,
                "texto": texto,
                "tokens": _tokens(f"{titulo} {texto}"),
            })
    return trechos


def buscar_docs(consulta: str, k: int = K_PADRAO, pasta: Path = PASTA_DOCS) -> dict:
    consulta = (consulta or "").strip()
    if not consulta:
        return {"erro": "consulta vazia"}
    termos = _tokens(consulta)
    if not termos:
        return {"erro": "a consulta não tem palavras úteis; use termos do assunto"}
    k = max(1, min(int(k or K_PADRAO), K_MAXIMO))

    trechos = _carregar_trechos(pasta)
    if not trechos:
        return {"erro": "nenhum documento encontrado na base"}

    n = len(trechos)
    media = sum(len(t["tokens"]) for t in trechos) / n
    df = Counter()
    for t in trechos:
        df.update(set(t["tokens"]))

    pontuados = []
    for t in trechos:
        freq = Counter(t["tokens"])
        tam = len(t["tokens"]) or 1
        score = 0.0
        for termo in set(termos):
            if termo not in freq:
                continue
            idf = math.log(1 + (n - df[termo] + 0.5) / (df[termo] + 0.5))
            f = freq[termo]
            score += idf * (f * (K1 + 1)) / (f + K1 * (1 - B + B * tam / media))
        if score > 0:
            pontuados.append((score, t))

    pontuados.sort(key=lambda x: x[0], reverse=True)
    resultados = []
    for score, t in pontuados[:k]:
        texto = t["texto"]
        if len(texto) > TAMANHO_TRECHO:
            texto = texto[:TAMANHO_TRECHO].rsplit(" ", 1)[0] + " ..."
        resultados.append({
            "arquivo": t["arquivo"],
            "secao": t["secao"],
            "trecho": texto,
            "score": round(score, 3),
        })

    if not resultados:
        return {"resultados": [], "mensagem": "nenhum trecho encontrado para esta consulta"}
    return {"resultados": resultados}
