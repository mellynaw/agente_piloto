"""Cliente de LLM com provedor trocável por configuração.

Todos os provedores usam a interface compatível com a OpenAI. Quem escolhe o provedor é o
config.toml (ou as variáveis AGENTE_PROVEDOR e AGENTE_MODELO). Requer Python 3.11+ (tomllib).
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from openai import OpenAI

RAIZ = Path(__file__).resolve().parent.parent
CONFIG_PADRAO = RAIZ / "config.toml"
ARQUIVO_ENV = RAIZ / ".env"


def carregar_env(caminho: Path = ARQUIVO_ENV) -> None:
    """Lê pares CHAVE=valor do .env para o ambiente. Não sobrescreve variáveis já definidas
    e ignora linhas vazias ou valores vazios (ex.: GROQ_API_KEY= sem valor)."""
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        chave, valor = chave.strip(), valor.strip().strip('"').strip("'")
        if chave and valor and chave not in os.environ:
            os.environ[chave] = valor


@dataclass(frozen=True)
class ConfigLLM:
    provedor: str
    base_url: str
    modelo: str
    env_chave: str


def carregar_config(caminho: Path = CONFIG_PADRAO) -> ConfigLLM:
    with open(caminho, "rb") as f:
        cfg = tomllib.load(f)

    provedor = os.environ.get("AGENTE_PROVEDOR") or cfg["llm"]["provedor"]
    if provedor not in cfg["provedores"]:
        raise ValueError(f"Provedor '{provedor}' não está em [provedores] no config.toml")

    p = cfg["provedores"][provedor]
    modelo = os.environ.get("AGENTE_MODELO") or p["modelo"]
    return ConfigLLM(provedor, p["base_url"], modelo, p["env_chave"])


def criar_cliente(cfg: ConfigLLM | None = None) -> tuple[OpenAI, str]:
    """Devolve (cliente, nome_do_modelo). Falha cedo se a chave não estiver no ambiente."""
    carregar_env()
    cfg = cfg or carregar_config()
    chave = os.environ.get(cfg.env_chave)
    if not chave:
        raise RuntimeError(f"{cfg.env_chave} não definida no ambiente (provedor: {cfg.provedor})")
    return OpenAI(api_key=chave, base_url=cfg.base_url), cfg.modelo
