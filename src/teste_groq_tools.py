"""Teste de tool calling no Groq (API compatível com a OpenAI).

Uso (a partir de agente_piloto/):
    GROQ_API_KEY=... uv run --with openai python src/teste_groq_tools.py
    GROQ_API_KEY=... uv run --with openai python src/teste_groq_tools.py llama-3.3-70b-versatile

Sem argumentos, lista os modelos da conta e testa os que parecem de chat.
Não imprime a chave. Grava o resultado em saidas/teste_groq_tools.json.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from openai import OpenAI

BASE_URL = "https://api.groq.com/openai/v1"
SAIDA = Path(__file__).resolve().parent.parent / "saidas" / "teste_groq_tools.json"

FERRAMENTA = {
    "type": "function",
    "function": {
        "name": "calcular",
        "description": "Calcula uma expressão aritmética simples e devolve o resultado.",
        "parameters": {
            "type": "object",
            "properties": {
                "expressao": {"type": "string", "description": "Ex.: '12 * 7.5'"}
            },
            "required": ["expressao"],
            "additionalProperties": False,
        },
    },
}

PERGUNTA = "Quanto é 12 vezes 7,5? Use a ferramenta calcular."


def testar_modelo(cliente: OpenAI, modelo: str) -> dict:
    inicio = time.time()
    try:
        r1 = cliente.chat.completions.create(
            model=modelo,
            messages=[{"role": "user", "content": PERGUNTA}],
            tools=[FERRAMENTA],
            tool_choice="auto",
            max_tokens=300,
        )
    except Exception as e:  # erro de acesso, limite, modelo inexistente etc.
        return {"modelo": modelo, "ok": False, "etapa": "chamada 1", "erro": str(e)[:300]}

    msg = r1.choices[0].message
    if not msg.tool_calls:
        return {
            "modelo": modelo,
            "ok": False,
            "etapa": "chamada 1",
            "motivo": "o modelo não chamou a ferramenta",
            "resposta": (msg.content or "")[:300],
        }

    chamada = msg.tool_calls[0]
    try:
        args = json.loads(chamada.function.arguments)
    except json.JSONDecodeError:
        return {
            "modelo": modelo,
            "ok": False,
            "etapa": "argumentos",
            "motivo": "argumentos não são JSON válido",
            "bruto": chamada.function.arguments[:300],
        }

    # Executa a ferramenta de verdade (só aritmética com caracteres permitidos).
    expr = str(args.get("expressao", ""))
    if not set(expr) <= set("0123456789+-*/(). "):
        resultado = "erro: expressão não permitida"
    else:
        resultado = str(eval(expr, {"__builtins__": {}}, {}))  # noqa: S307 (filtrado acima)

    try:
        r2 = cliente.chat.completions.create(
            model=modelo,
            messages=[
                {"role": "user", "content": PERGUNTA},
                msg.model_dump(exclude_none=True),
                {"role": "tool", "tool_call_id": chamada.id, "content": resultado},
            ],
            tools=[FERRAMENTA],
            max_tokens=300,
        )
    except Exception as e:
        return {"modelo": modelo, "ok": False, "etapa": "chamada 2", "erro": str(e)[:300]}

    final = r2.choices[0].message.content or ""
    return {
        "modelo": modelo,
        "ok": "90" in final,
        "argumentos": args,
        "resultado_ferramenta": resultado,
        "resposta_final": final[:300],
        "segundos": round(time.time() - inicio, 2),
        "uso": {
            "entrada": r1.usage.prompt_tokens if r1.usage else None,
            "saida": r1.usage.completion_tokens if r1.usage else None,
        },
    }


def main() -> None:
    chave = os.environ.get("GROQ_API_KEY")
    if not chave:
        sys.exit("GROQ_API_KEY não definida.")
    cliente = OpenAI(api_key=chave, base_url=BASE_URL)

    if len(sys.argv) > 1:
        modelos = sys.argv[1:]
    else:
        todos = [m.id for m in cliente.models.list().data]
        # Filtra nomes que costumam ser de chat; a lista real vem da conta.
        modelos = [m for m in todos if any(p in m for p in ("llama", "qwen", "gpt-oss", "mixtral", "gemma"))]
        print(f"{len(todos)} modelos na conta; testando {len(modelos)} de chat.")

    resultados = [testar_modelo(cliente, m) for m in modelos]
    SAIDA.parent.mkdir(exist_ok=True)
    SAIDA.write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")

    for r in resultados:
        status = "OK " if r.get("ok") else "FALHOU"
        detalhe = r.get("motivo") or r.get("erro") or f'{r.get("segundos")}s'
        print(f"[{status}] {r['modelo']}: {detalhe}")
    print(f"\nResultado completo em {SAIDA}")


if __name__ == "__main__":
    main()
