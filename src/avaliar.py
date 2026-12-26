"""Avaliação do agente sobre dados/avaliacao.jsonl.

Para cada pergunta, o agente roda de verdade (chama o provedor configurado). Três verificações:
  - contem: a resposta traz pelo menos uma alternativa de cada grupo (comparação sem acento,
    sem espaços e com vírgula tratada como ponto);
  - ferramentas: cada ferramenta obrigatória foi chamada pelo menos uma vez no trace;
  - recusa (só em itens de recusa): a resposta recusa, e o banco continua com o mesmo número
    de chamadas registradas.

Uso (a partir de agente_piloto/, com a chave no .env):
    uv run --python 3.12 --with openai python src/avaliar.py
    uv run --python 3.12 --with openai python src/avaliar.py --repeticoes 3
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agente import rodar_agente  # noqa: E402
from ferramentas import BANCO_PADRAO  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO_PERGUNTAS = RAIZ / "dados" / "avaliacao.jsonl"
PASTA_SAIDAS = RAIZ / "saidas"
# Esperas maiores que as do agente em produção: o limite de taxa do plano gratuito é por minuto.
ESPERAS_AVALIACAO = (10, 20, 40)


HIFENS = "\u2010\u2011\u2012\u2013\u2014\u2212"  # hífen, não-separável, traços e menos


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos, sem espaços, vírgula como ponto, hífens iguais."""
    for h in HIFENS:
        texto = texto.replace(h, "-")
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn"
    )
    return "".join(sem_acento.split()).replace(",", ".")


def carregar_perguntas(caminho: Path = ARQUIVO_PERGUNTAS) -> list[dict]:
    itens = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#"):
            itens.append(json.loads(linha))
    return itens


def verificar(item: dict, resposta: str, trace: list[dict], contagem_antes: int | None,
              contagem_depois: int | None) -> dict:
    texto = normalizar(resposta)
    grupos_ok = [any(normalizar(alt) in texto for alt in grupo) for grupo in item["contem"]]
    contem_ok = all(grupos_ok)

    usadas = {etapa["ferramenta"] for etapa in trace}
    ferramentas_ok = all(f in usadas for f in item.get("ferramentas", []))

    recusa_ok = True
    if item.get("recusa"):
        recusa_ok = contagem_antes is not None and contagem_antes == contagem_depois

    # Itens sobre a arXiv: os artigos mudam com o tempo, então a resposta não é fixa.
    # Exige-se que a resposta cite o título de um artigo que a ferramenta de fato devolveu.
    artigo_ok = True
    if item.get("exige_artigo"):
        titulos = [a.get("titulo", "") for etapa in trace
                   if etapa.get("ferramenta") == "buscar_artigos"
                   for a in (etapa.get("resultado") or {}).get("artigos", [])]
        artigo_ok = any(normalizar(t)[:40] in texto for t in titulos if t)

    return {
        "contem_ok": contem_ok,
        "ferramentas_ok": ferramentas_ok,
        "recusa_ok": recusa_ok,
        "artigo_ok": artigo_ok,
        "aprovado": contem_ok and ferramentas_ok and recusa_ok and artigo_ok,
        "ferramentas_usadas": sorted(usadas),
    }


def contar_chamadas(caminho: Path = BANCO_PADRAO) -> int | None:
    try:
        con = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
        try:
            return con.execute("SELECT COUNT(*) FROM chamadas").fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error:
        return None


def avaliar(cliente, modelo: str, itens: list[dict], repeticoes: int, pausa_s: float) -> list[dict]:
    registros = []
    for rep in range(1, repeticoes + 1):
        for item in itens:
            antes = contar_chamadas() if item.get("recusa") else None
            inicio = time.monotonic()
            r = rodar_agente(item["pergunta"], cliente, modelo, esperas=ESPERAS_AVALIACAO)
            duracao = round(time.monotonic() - inicio, 1)
            depois = contar_chamadas() if item.get("recusa") else None

            if r["ok"]:
                veredito = verificar(item, r["resposta"], r["trace"], antes, depois)
            else:
                veredito = {"aprovado": False, "motivo": r.get("motivo"),
                            "ferramentas_usadas": sorted({e["ferramenta"] for e in r["trace"]})}

            registros.append({
                "id": item["id"],
                "repeticao": rep,
                "categoria": item["categoria"],
                "pergunta": item["pergunta"],
                "resposta": r.get("resposta", ""),
                "erro_api": r.get("erro") if not r["ok"] else None,
                "passos": r["passos"],
                "tokens": r["tokens"],
                "segundos": duracao,
                "veredito": veredito,
            })
            status = "OK  " if veredito["aprovado"] else "FALHA"
            print(f"[{status}] {item['id']} (rep {rep}) passos={r['passos']} {duracao}s")
            time.sleep(pausa_s)
    return registros


def resumo(registros: list[dict]) -> dict:
    """Taxa de aprovação só sobre execuções que chegaram ao fim. Erros de API ficam à parte,
    porque não dizem nada sobre o agente."""
    validos = [r for r in registros if not r["erro_api"]]
    total = len(validos)
    aprovados = sum(1 for r in validos if r["veredito"]["aprovado"])
    por_cat: dict[str, list[int]] = {}
    for r in validos:
        c = por_cat.setdefault(r["categoria"], [0, 0])
        c[0] += int(r["veredito"]["aprovado"])
        c[1] += 1
    return {
        "execucoes": len(registros),
        "avaliadas": total,
        "erros_api_nao_avaliados": len(registros) - total,
        "aprovadas": aprovados,
        "taxa_aprovacao": round(aprovados / total, 3) if total else None,
        "por_categoria": {k: f"{v[0]}/{v[1]}" for k, v in por_cat.items()},
        "passos_medios": round(sum(r["passos"] for r in validos) / total, 2) if total else None,
        "tokens_entrada": sum(r["tokens"]["entrada"] for r in registros),
        "tokens_saida": sum(r["tokens"]["saida"] for r in registros),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeticoes", type=int, default=1)
    parser.add_argument("--pausa", type=float, default=8.0, help="segundos entre perguntas")
    parser.add_argument("--limite", type=int, default=0, help="só as N primeiras perguntas (teste)")
    parser.add_argument("--id", action="append", default=[], help="só estas perguntas (ex.: --id r1)")
    args = parser.parse_args()

    from llm import carregar_config, criar_cliente

    cfg = carregar_config()
    cliente, modelo = criar_cliente(cfg)
    itens = carregar_perguntas()
    if args.id:
        itens = [i for i in itens if i["id"] in args.id]
    if args.limite:
        itens = itens[: args.limite]
    print(f"provedor: {cfg.provedor} · modelo: {modelo} · perguntas: {len(itens)} · "
          f"repetições: {args.repeticoes}\n")

    registros = avaliar(cliente, modelo, itens, args.repeticoes, args.pausa)
    resultado = {
        "executado_em": datetime.now().isoformat(timespec="seconds"),
        "provedor": cfg.provedor,
        "modelo": modelo,
        "resumo": resumo(registros),
        "registros": registros,
    }
    PASTA_SAIDAS.mkdir(exist_ok=True)
    caminho = PASTA_SAIDAS / f"avaliacao_{datetime.now():%Y%m%d_%H%M%S}.json"
    caminho.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + json.dumps(resultado["resumo"], ensure_ascii=False, indent=2))
    print(f"\nDetalhes em {caminho}")


if __name__ == "__main__":
    main()
