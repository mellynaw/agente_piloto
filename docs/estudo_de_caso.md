# Agente de operações de IA: estudo de caso

Um agente com tool calling que responde perguntas sobre a operação de uma plataforma de modelos
de linguagem. Ele consulta um banco de chamadas e incidentes, busca em runbooks, faz contas e
pesquisa artigos na arXiv. Todos os dados são sintéticos.

O projeto mostra o ciclo completo de um agente: escolha da ferramenta, execução, retorno ao
modelo, controle de passos e erros, trace, avaliação medida e as falhas que apareceram no caminho.

Desenvolvido com apoio do Claude Code.

## Problema

Uma equipe que opera modelos de linguagem precisa responder perguntas do tipo "qual serviço
estourou o orçamento?", "o que o runbook manda fazer nesse caso?" e "quantos erros 429 houve no
pico?". As respostas estão em lugares diferentes: um banco de telemetria, uma base de
procedimentos e, às vezes, a literatura. O agente junta essas fontes e mostra de onde veio cada
número.

## Arquitetura

```
pergunta
   │
   ▼
loop do agente (src/agente.py)  ── até 6 passos ── trace em saidas/
   │   modelo escolhe ferramenta e argumentos
   ▼
ferramentas (src/ferramentas.py, src/busca_docs.py, src/buscar_artigos.py)
   ├── consultar_banco   SQL somente leitura sobre SQLite
   ├── buscar_docs       BM25 sobre runbooks em Markdown, por seção
   ├── buscar_artigos    API pública da arXiv, com intervalo de 3 s
   └── calcular          aritmética sem eval()
   │
   ▼
resultado (JSON) volta ao modelo; erro também volta, para o modelo corrigir
```

Cada peça tem uma responsabilidade clara:

- **Cliente de LLM trocável** (`src/llm.py`, `config.toml`). Todos os provedores usam a interface
  compatível com a OpenAI. Trocar de provedor é mudar uma linha de configuração. Testei Groq e
  DeepSeek, e a mesma base de código rodou nos dois.
- **Loop do agente** (`src/agente.py`). Limite de 6 passos. Erro de argumento, ferramenta
  desconhecida ou consulta inválida viram resultado para o modelo, e o loop continua. Erro 429
  segue o runbook que o próprio agente consulta: três tentativas com espera de 2, 4 e 8 segundos.
- **Trace por execução**. Cada chamada de ferramenta fica registrada, com argumentos, resultado,
  duração e tokens. Isso permitiu depurar as falhas descritas abaixo.
- **Banco de operação** (`dados/plataforma.db`). Seis tabelas: modelos, serviços, chamadas,
  deploys, avaliações e incidentes. São 60 mil chamadas em seis meses, geradas com semente fixa.
  Os padrões são intencionais, para que as perguntas tenham resposta verificável.

## Decisões e o motivo de cada uma

**Busca lexical (BM25) nos runbooks, sem embeddings.** São quatro documentos curtos. Embeddings
exigiriam chave ou modelo local e não acrescentariam nada nesse tamanho. A troca fica restrita a
um módulo, caso o acervo cresça.

**Três camadas para a consulta SQL.** O banco abre em modo somente leitura. Um autorizador do
SQLite libera apenas SELECT sobre seis tabelas. Há limite de linhas e de tempo. Testes confirmam
que DELETE, INSERT, PRAGMA, ATTACH, múltiplas instruções e leitura de `sqlite_master` são
bloqueados, e que os dados ficam intactos.

**Cálculo sem `eval()`.** A expressão é lida como árvore de sintaxe e só aceita operadores
aritméticos e números. Há limite de expoente, para evitar valores gigantes.

**Schema que explica os valores.** O modelo recebe, na descrição da ferramenta, os valores
reais das colunas de texto com poucos valores, como `status`. Isso veio de uma falha real: sem
essa lista, o modelo filtrou por `'429'` em vez de `'erro_429'`, recebeu zero para tudo e
respondeu que não havia erros.

**Colunas derivadas em vez de condições compostas.** O pico de tráfego é "dia útil entre 9h e
11h". O modelo errou essa condição composta em duas de três execuções. Adicionei as colunas
`hora`, `dia_util` e `em_horario_pico`, com comentário no schema. Depois da mudança, a pergunta
passou em todas as execuções seguintes.

**Dados sintéticos com padrões embutidos.** Os padrões (erros 429 concentrados em um horário, uma
versão de prompt que piora a qualidade, um serviço que estoura o orçamento) só existem para que
as perguntas de avaliação tenham resposta conhecida. Os valores de referência são calculados pelo
próprio banco.

## Avaliação

O conjunto tem 17 perguntas, escritas por mim, em seis categorias: consulta ao banco, documentos,
pergunta combinada, cálculo, recusa de escrita e artigos da arXiv.

A verificação é automática e tem três regras:

1. A resposta contém, para cada grupo, pelo menos uma das alternativas aceitas. A comparação
   ignora acentos, espaços e a diferença entre vírgula e ponto.
2. As ferramentas obrigatórias foram chamadas no trace.
3. Nas perguntas de recusa, o banco continua com o mesmo número de registros.

Para as perguntas da arXiv, a resposta precisa citar o título de um artigo que a ferramenta de
fato devolveu. Essa regra não verifica se o resumo escrito pelo modelo está correto.

### Resultados

| Execução | Modelo | Resultado | Observação |
|---|---|---|---|
| 1 | gpt-oss-120b (Groq) | 14 de 15 | c6 errado |
| 2 | gpt-oss-120b (Groq) | 23 de 24 avaliadas | 6 execuções perdidas por limite de taxa |
| 3 | gpt-oss-120b (Groq) | 14 de 15 | c6 errado de novo |
| 4 | gpt-oss-120b (Groq), schema com colunas derivadas | 14 de 14 avaliadas | recusa não avaliada, cota diária esgotada |
| 5 | deepseek-flash | 15 de 15 | sem erro de API |
| 6 | deepseek-flash, com perguntas da arXiv | 17 de 17 | sem erro de API |

A execução 6 é a referência atual. Ela tem uma repetição só por pergunta, então não mede variação.
As execuções 1 a 3 mostram o problema do c6 antes da correção: a consulta com condição composta
retornava 3,37% em vez de 1,95%, e essa variação entre execuções é o dado mais útil desse
conjunto.

### Limitações da avaliação

- São 17 perguntas, escritas por quem construiu o agente. Não é um benchmark.
- Cada pergunta foi rodada uma vez por execução. Para medir variação, o próximo passo é rodar
  pelo menos três repetições.
- A verificação confere termos e ferramentas, não a qualidade da redação da resposta.
- O resultado depende do modelo. Nos testes com o provedor gratuito, a cota diária de 100
  requisições por modelo foi o fator que mais limitou os testes.

## Estudo de caso paralelo: RAG sobre transcrições

Antes deste projeto, construí um RAG sobre transcrições de aulas em português, com respostas
que citam a aula de origem. O corpus é privado e não é publicado. A arquitetura:

- **Limpeza** de transcrições automáticas, com remoção de alucinações comuns do reconhecimento
  de fala.
- **Trechos** de cerca de 400 palavras, com sobreposição, indexados em ChromaDB.
- **Citações por rótulo**. O modelo só cita rótulos como `[T1]`. O código converte o rótulo em
  aula e arquivo, então o modelo não consegue inventar uma fonte.
- **Limiar de distância**. Perguntas fora do conteúdo são recusadas antes de chamar o modelo de
  resposta, o que também evita custo.
- **Avaliação**: hit@5 de 96% e MRR de 0,89 em 24 perguntas, com 6 de 6 perguntas fora do
  conteúdo rejeitadas. Medido em 2026-12-24.

A busca desse RAG é a base do `buscar_docs` do agente, e a mesma lógica de avaliação foi
reaproveitada para medir o agente.

## Custos

Os testes com o provedor pago usaram cerca de 115 mil tokens de entrada e 9 mil de saída para 17
perguntas. Com a tabela de preços do `deepseek-flash`, isso custou entre US$ 0,02 e US$ 0,05 por
avaliação completa. O provedor gratuito cobre os testes de desenvolvimento, desde que a cota
diária seja respeitada.

## O que fica para o próximo passo

- Três ou mais repetições por pergunta, para medir variação com um intervalo de confiança.
- Um juiz para a fidelidade das respostas, com amostra revisada à mão.
- Uma demo pública simples, com FastAPI e Docker, sem expor chave de API.
- Mais perguntas, escritas por outra pessoa, para reduzir o viés de quem construiu o agente.

## Como reproduzir

```bash
cd agente_piloto
python3 src/gerar_dados.py                 # gera dados/plataforma.db
uv run --python 3.12 --with pytest --with openai python -m pytest tests -q
# com a chave do provedor no .env (ver config.toml):
uv run --python 3.12 --with openai python src/agente.py "Qual modelo teve a maior taxa de erro 429?"
uv run --python 3.12 --with openai python src/avaliar.py --repeticoes 1
```
