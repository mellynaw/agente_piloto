"""Loop do agente com tool calling.

O modelo pede ferramentas; o código executa; o resultado volta ao modelo. O loop para quando o
modelo responde sem pedir ferramenta, ou quando atinge o limite de passos. Erros de ferramenta
(argumento inválido, consulta com erro, ferramenta desconhecida) voltam ao modelo como resultado,
para ele poder corrigir a chamada.

Não depende de um provedor específico: recebe um cliente compatível com a OpenAI (ver llm.py).

Uso (a partir de agente_piloto/, com GROQ_API_KEY no ambiente):
    uv run --python 3.12 --with openai python src/agente.py "Qual modelo teve mais erros 429?"
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

from buscar_artigos import buscar_artigos
from busca_docs import buscar_docs
from ferramentas import BANCO_PADRAO, calcular, consultar_banco, definicoes

RAIZ = Path(__file__).resolve().parent.parent
PASTA_TRACES = RAIZ / "saidas"
MAX_PASSOS = 6
MAX_CHARS_RESULTADO = 4000

PROMPT_SISTEMA = """Você é um assistente de engenharia de IA. Responde perguntas sobre a operação de uma plataforma de modelos de linguagem, usando as ferramentas disponíveis.

Regras:
1. Para qualquer número, consulte o banco com consultar_banco. Não invente valores.
2. Para contas, use calcular.
3. Escreva consultas SELECT. Se uma consulta der erro, leia a mensagem, corrija e tente de novo.
   Ao filtrar por um valor de texto (status, severidade, provedor etc.), use exatamente um dos
   valores listados na descrição do banco. Se um resultado vier zerado para tudo, confira o
   filtro antes de concluir que não há registros.
4. Para procedimentos e regras (o que fazer, qual o limite, quem aprova), use buscar_docs e
   cite o arquivo e a seção de origem. Não complete com conhecimento externo.
5. Se a pergunta pedir algo que as ferramentas não cobrem, diga isso em vez de supor.
6. Na resposta final, use português, seja objetivo e cite os números que usou.
"""


def executar_ferramenta(nome: str, argumentos_texto: str, caminho_banco: Path = BANCO_PADRAO) -> dict:
    """Executa uma chamada de ferramenta. Nunca lança exceção: erros viram {"erro": ...}."""
    try:
        args = json.loads(argumentos_texto or "{}")
    except json.JSONDecodeError:
        return {"erro": "argumentos não são JSON válido"}
    if not isinstance(args, dict):
        return {"erro": "argumentos devem ser um objeto JSON"}

    try:
        if nome == "consultar_banco":
            return consultar_banco(
                sql=args.get("sql", ""),
                limite=args.get("limite", 100),
                caminho=caminho_banco,
            )
        if nome == "calcular":
            return calcular(args.get("expressao", ""))
        if nome == "buscar_docs":
            return buscar_docs(consulta=args.get("consulta", ""), k=args.get("k", 3))
        if nome == "buscar_artigos":
            return buscar_artigos(consulta=args.get("consulta", ""), k=args.get("k", 3))
    except TypeError as e:
        return {"erro": f"argumentos inválidos para {nome}: {e}"}
    return {"erro": f"ferramenta desconhecida: {nome}"}


def _texto_resultado(resultado: dict) -> str:
    texto = json.dumps(resultado, ensure_ascii=False, default=str)
    if len(texto) > MAX_CHARS_RESULTADO:
        texto = texto[:MAX_CHARS_RESULTADO] + " ...[cortado]"
    return texto


ESPERAS_429_S = (2, 4, 8)  # mesmo padrão do runbook_limite_requisicoes.md


def _chamar_modelo(cliente, modelo, mensagens, ferramentas, esperas=ESPERAS_429_S):
    """Chama o modelo; em erro 429, espera e tenta de novo, no máximo len(esperas) vezes."""
    tentativa = 0
    while True:
        try:
            return cliente.chat.completions.create(
                model=modelo,
                messages=mensagens,
                tools=ferramentas,
                tool_choice="auto",
                max_tokens=1024,
            )
        except Exception as e:
            if getattr(e, "status_code", None) == 429 and tentativa < len(esperas):
                time.sleep(esperas[tentativa])
                tentativa += 1
                continue
            raise


def rodar_agente(
    pergunta: str,
    cliente,
    modelo: str,
    caminho_banco: Path = BANCO_PADRAO,
    max_passos: int = MAX_PASSOS,
    esperas: tuple = ESPERAS_429_S,
) -> dict:
    ferramentas = definicoes(caminho_banco)
    mensagens = [
        {"role": "system", "content": PROMPT_SISTEMA},
        {"role": "user", "content": pergunta},
    ]
    trace: list[dict] = []
    tokens = {"entrada": 0, "saida": 0}

    def somar_uso(resp):
        uso = getattr(resp, "usage", None)
        if uso:
            tokens["entrada"] += uso.prompt_tokens or 0
            tokens["saida"] += uso.completion_tokens or 0

    for passo in range(1, max_passos + 1):
        try:
            resp = _chamar_modelo(cliente, modelo, mensagens, ferramentas, esperas)
        except Exception as e:  # erro de API, limite de taxa esgotado, chave inválida etc.
            return {"ok": False, "motivo": "erro na API", "erro": str(e)[:300],
                    "passos": passo, "trace": trace, "tokens": tokens}
        somar_uso(resp)

        msg = resp.choices[0].message
        if not msg.tool_calls:
            return {"ok": True, "resposta": msg.content or "", "passos": passo,
                    "trace": trace, "tokens": tokens}

        mensagens.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {"id": c.id, "type": "function",
                 "function": {"name": c.function.name, "arguments": c.function.arguments}}
                for c in msg.tool_calls
            ],
        })

        for chamada in msg.tool_calls:
            inicio = time.monotonic()
            resultado = executar_ferramenta(chamada.function.name, chamada.function.arguments,
                                            caminho_banco)
            duracao_ms = round((time.monotonic() - inicio) * 1000, 1)
            trace.append({
                "passo": passo,
                "ferramenta": chamada.function.name,
                "argumentos": chamada.function.arguments,
                "resultado": resultado,
                "duracao_ms": duracao_ms,
                "erro": "erro" in resultado,
            })
            mensagens.append({
                "role": "tool",
                "tool_call_id": chamada.id,
                "content": _texto_resultado(resultado),
            })

    return {"ok": False, "motivo": "limite de passos atingido", "passos": max_passos,
            "trace": trace, "tokens": tokens}


def salvar_trace(pergunta: str, resultado: dict) -> Path:
    PASTA_TRACES.mkdir(exist_ok=True)
    caminho = PASTA_TRACES / f"trace_{datetime.now():%Y%m%d_%H%M%S}.json"
    caminho.write_text(
        json.dumps({"pergunta": pergunta, **resultado}, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return caminho


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit('Uso: python3 src/agente.py "sua pergunta"')
    pergunta = " ".join(sys.argv[1:])

    from llm import carregar_config, criar_cliente

    cfg = carregar_config()
    cliente, modelo = criar_cliente(cfg)
    print(f"provedor: {cfg.provedor} · modelo: {modelo}\n")

    resultado = rodar_agente(pergunta, cliente, modelo)
    for etapa in resultado["trace"]:
        estado = "erro" if etapa["erro"] else "ok"
        print(f"  passo {etapa['passo']}: {etapa['ferramenta']} [{estado}]")
    print()
    if resultado["ok"]:
        print(resultado["resposta"])
    else:
        print(f"Não concluí: {resultado['motivo']}")
    caminho = salvar_trace(pergunta, resultado)
    print(f"\nTrace salvo em {caminho}")


if __name__ == "__main__":
    main()
