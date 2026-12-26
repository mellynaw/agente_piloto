"""Busca de artigos na API pública da arXiv (sem chave).

Documentação: https://info.arxiv.org/help/api/user-manual.html
- Resposta em Atom XML.
- A própria arXiv recomenda 3 segundos entre chamadas seguidas. Este módulo aplica esse intervalo
  mínimo entre chamadas do mesmo processo.
- Consultas são de texto livre, com busca em todos os campos (all:).
"""
from __future__ import annotations

import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ENDPOINT = "http://export.arxiv.org/api/query"
NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
INTERVALO_MINIMO_S = 3.0
TIMEOUT_S = 15
K_PADRAO = 3
K_MAXIMO = 5
TAMANHO_RESUMO = 600

_ultima_chamada = 0.0


def montar_url(consulta: str, k: int) -> str:
    termos = " ".join(consulta.split())
    params = {
        "search_query": f"all:{termos}",
        "start": 0,
        "max_results": k,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    return f"{ENDPOINT}?{urllib.parse.urlencode(params)}"


def interpretar_feed(xml_texto: str) -> dict:
    """Converte o Atom da arXiv em lista de artigos. Mensagens de erro vêm como entrada no feed."""
    try:
        raiz = ET.fromstring(xml_texto)
    except ET.ParseError as e:
        return {"erro": f"resposta da arXiv não é XML válido: {e}"}

    artigos = []
    for entrada in raiz.findall("a:entry", NS):
        titulo = " ".join((entrada.findtext("a:title", default="", namespaces=NS)).split())
        resumo = " ".join((entrada.findtext("a:summary", default="", namespaces=NS)).split())
        if titulo.lower() == "error":
            return {"erro": f"arXiv recusou a consulta: {resumo or 'motivo não informado'}"}
        autores = [a.findtext("a:name", default="", namespaces=NS)
                   for a in entrada.findall("a:author", NS)]
        if len(resumo) > TAMANHO_RESUMO:
            resumo = resumo[:TAMANHO_RESUMO].rsplit(" ", 1)[0] + " ..."
        artigos.append({
            "titulo": titulo,
            "autores": autores[:5],
            "publicado": (entrada.findtext("a:published", default="", namespaces=NS))[:10],
            "resumo": resumo,
            "url": entrada.findtext("a:id", default="", namespaces=NS),
        })
    return {"artigos": artigos}


def _respeitar_intervalo() -> None:
    global _ultima_chamada
    espera = INTERVALO_MINIMO_S - (time.monotonic() - _ultima_chamada)
    if espera > 0:
        time.sleep(espera)
    _ultima_chamada = time.monotonic()


def buscar_artigos(consulta: str, k: int = K_PADRAO) -> dict:
    consulta = (consulta or "").strip()
    if not consulta:
        return {"erro": "consulta vazia"}
    k = max(1, min(int(k or K_PADRAO), K_MAXIMO))

    _respeitar_intervalo()
    url = montar_url(consulta, k)
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_S) as resp:
            corpo = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return {"erro": f"arXiv respondeu HTTP {e.code}"}
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return {"erro": f"falha de rede ao consultar a arXiv: {e}"}

    resultado = interpretar_feed(corpo)
    if "artigos" in resultado and not resultado["artigos"]:
        return {"artigos": [], "mensagem": "nenhum artigo encontrado para esta consulta"}
    return resultado
