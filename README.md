# Agente Piloto

Agente com tool calling que opera uma plataforma fictícia de modelos de linguagem. Ele responde
perguntas de engenharia de IA combinando três fontes: um banco de operação (SQL), uma base de
runbooks e políticas (RAG) e uma API pública de artigos.

Tudo que é de empresa, pessoa, preço e incidente é inventado. A API pública será a da arXiv,
sem chave (a confirmar na documentação antes do uso).

Projeto de portfólio. O RAG de transcrições (`~/projetos_claude/rag_transcricoes`) é o estudo
de caso: a busca dele é a base da ferramenta de documentos, e as métricas de avaliação seguem o
mesmo modelo.

## Objetivo

Mostrar o ciclo completo de um agente: o modelo escolhe a ferramenta, o código executa, o
resultado volta ao modelo, com limite de passos, tratamento de erro, trace e avaliação medida.

## Ferramentas planejadas

| Ferramenta | Fonte | Observação |
|---|---|---|
| `buscar_docs` | RAG sobre `dados/docs/*.md` | Busca top-k com citação do arquivo |
| `consultar_banco` | SQLite (`dados/plataforma.db`) | Só SELECT, com allowlist de tabelas e limite de linhas |
| `calcular` | Expressão aritmética segura | Evita que o modelo faça conta de cabeça |
| `buscar_artigos` | API pública da arXiv (sem chave) | Intervalo mínimo de 3 s entre chamadas; testes com resposta gravada |

## Dados

`src/gerar_dados.py` gera `dados/plataforma.db` com semente fixa. As tabelas são `modelos`,
`servicos`, `chamadas` (60 mil linhas, seis meses), `deploys`, `avaliacoes` e `incidentes`.

Padrões embutidos, usados pelas perguntas de avaliação:

- o `atlas-medio` tem cerca de 26% de erros 429 em dias úteis entre 9h e 11h, contra 2% no
  resto do tempo;
- o prompt v3 do atendimento (3 a 10/11/2026) tem nota de avaliação em torno de 70, contra 84
  da v2, e taxa de erro de ferramenta de cerca de 7%, contra 1%; foi revertido em 10/11;
- o `copiloto_vendas` ultrapassa o orçamento em dezembro, por aumento de tokens por chamada.

`dados/docs/` tem quatro runbooks escritos à mão: limite de requisições, política de orçamento,
checklist de deploy de prompt e severidades de incidente. Eles são a fonte de verdade do RAG.

## Decisões

- Dados sintéticos gerados por script com semente fixa, reproduzíveis e sem dados de pessoas
  reais. Os preços são fictícios e não representam tabelas de nenhum provedor.
- Provedor de LLM trocável por configuração, sem mudar código. O cliente usa a interface
  compatível com a OpenAI; `config.toml` define `base_url`, nome do modelo e a variável de
  ambiente com a chave. Candidatos: Groq (demo gratuito), DeepSeek, OpenAI.
- Provedor de embeddings também trocável: OpenAI (`text-embedding-3-small`, como no RAG de
  transcrições) ou um modelo local gratuito.
- Loop do agente escrito à mão antes de qualquer framework.
- Modelos da família SWE (Cognition) não entram como opção: não verifiquei disponibilidade
  em API gratuita.

## Etapas

1. Dados sintéticos e runbooks. Feito (ver "Estado atual").
2. Implementar as ferramentas, com testes sem chamar a API.
3. Loop do agente com tool calling, limite de passos e erros devolvidos ao modelo.
4. Trace por passo (ferramenta, argumentos, latência, tokens, custo).
5. Avaliação: perguntas com resposta esperada calculada por SQL (para `consultar_banco`) ou pelo
   trecho do runbook (para `buscar_docs`). Mede acerto, uso das ferramentas certas e passos.
   Compara com a versão só com RAG.
6. Demo pública (FastAPI + Docker) e texto de estudo de caso.

## Como rodar

Gerar os dados:

```bash
cd ~/projetos_claude/agente_piloto
python3 src/gerar_dados.py
```

Teste do provedor (precisa de `GROQ_API_KEY` no ambiente):

```bash
uv run --with openai python src/teste_groq_tools.py
```

## Estado atual
_Atualizado em 2026-12-25_

- **Pronto:**
  - dados sintéticos (`dados/plataforma.db`) com os padrões descritos acima;
  - quatro runbooks em `dados/docs/`;
  - config de provedor (`config.toml`) e cliente trocável (`src/llm.py`);
  - teste de tool calling no Groq. Confirmado com `openai/gpt-oss-120b`, `openai/gpt-oss-20b`,
    `openai/gpt-oss-safeguard-20b` e `qwen/qwen3.8-27b`. Os `llama-prompt-guard-2` não suportam
    (são classificadores).
  - `consultar_banco` (só SELECT, banco em modo somente leitura, allowlist de tabelas por
    autorizador do SQLite, limite de linhas e tempo) e `calcular` (expressões aritméticas sem
    `eval`), em `src/ferramentas.py`. 31 testes em `tests/test_ferramentas.py`, sem chamar API.
  - loop do agente em `src/agente.py`: limite de 6 passos, erros de ferramenta devolvidos ao
    modelo, trace salvo em `saidas/`. Testado com cliente falso (roteiro de respostas), 39
    testes no total. Não rodou com o modelo real ainda.
  - `buscar_docs` (`src/busca_docs.py`): busca BM25 nos runbooks, com seção e arquivo de origem.
    Escolhi busca lexical, sem embeddings, porque os documentos são poucos e curtos; a troca por
    embeddings fica restrita a esse módulo.
  - primeira execução real com o Groq: a pergunta sobre a taxa de 429 foi respondida, mas
    antes da correção o modelo filtrou o status com um valor errado. Corrigido listando os
    valores reais no schema.
  - avaliação (`src/avaliar.py`, perguntas em `dados/avaliacao.jsonl`): 15 perguntas em
    consulta, documentos, combinada, cálculo e recusa. Resultado medido em 2026-12-25:
    - execução 1: 14 de 15 aprovadas;
    - execução 2: 23 de 24 avaliadas, com 6 execuções perdidas por erro de API.
    - a pergunta c6 (taxa fora do pico) errou numa execução (3,37% em vez de 1,95%) e acertou
      na outra. Isso é variação real do modelo na escrita da consulta SQL.
  - limite medido na conta do Groq: `openai/gpt-oss-120b` tem 100 requisições por dia no plano
    gratuito. Uma repetição da avaliação usa cerca de 45. Os erros de API de 429 não são falhas
    do agente, e a taxa de aprovação não os conta.
  - execução 3 (2026-12-26, após a cota renovar): 14 de 15 aprovadas, sem erro de API.
    O c6 falhou de novo, com 3,37% (746 em 22.145). Com as três execuções até agora, esse valor
    apareceu em duas delas e o correto (1,95%) em uma. Não é ruído aleatório: o modelo tende a
    montar o mesmo filtro de pico errado.
  - correção aplicada: a tabela `chamadas` ganhou `hora`, `dia_util` e `em_horario_pico`, com
    comentário no schema que o modelo recebe. Execução 4 (2026-12-26): 14 de 14 avaliadas
    aprovadas, incluindo o c6. A r1 (recusa de escrita) não foi avaliada, porque a cota diária
    acabou nesse ponto. Ela passou nas execuções anteriores e precisa ser rodada de novo.
  - execução 5 com DeepSeek (`deepseek-flash`, 2026-12-26): 15 de 15 aprovadas, sem erro de API.
    Tokens: 88.663 de entrada e 7.292 de saída. Custo estimado: US$ 0,02 a 0,035, conforme o
    horário (ver preços em `config.toml`). Não usa a cota do Groq.
  - `buscar_artigos` (`src/buscar_artigos.py`): API pública da arXiv, sem chave, com intervalo
    mínimo de 3 s, como a própria documentação recomenda. Testada sem rede, com resposta Atom
    de exemplo, e uma chamada real confirmou o formato. 77 testes no total.
  - avaliação com `buscar_artigos` (execução 6, DeepSeek, 2026-12-26): 17 de 17 aprovadas, incluindo
    as duas perguntas da arXiv (a1 e a2) e a r1. Tokens: 115.199 de entrada e 8.820 de saída, custo
    estimado de US$ 0,02 a 0,05. Os artigos mudam com o tempo, então a regra verifica só que a
    resposta cita um título que a ferramenta devolveu, não que o resumo do artigo esteja certo.
  - estudo de caso escrito em `docs/estudo_de_caso.md`: arquitetura, decisões, falhas e
    resultados, com limitações. Sem nome de empregador nem dados do corpus privado.
- **Próximo passo:** demo simples (FastAPI e Docker, como planejado na etapa 6), e mais uma
  rodada de avaliação com repetições para medir variação.
- **Pendências:**
  - teste com mais perguntas por modelo (o atual é uma chamada só, então não mede confiabilidade);
  - confirmar o nome do modelo DeepSeek;
  - confirmar limites do plano gratuito do Groq na página de limites da conta;
  - confirmar endpoint e limites da API da arXiv;
  - escrever o conjunto de perguntas de avaliação.
