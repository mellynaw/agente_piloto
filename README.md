# Agente Piloto: Tool-Calling AI Agent

Agente de IA com **tool calling** que opera uma plataforma fictícia de modelos de linguagem. O sistema interpreta perguntas sobre engenharia de IA e decide quais ferramentas utilizar para consultar diferentes fontes de informação: um banco de dados operacional (SQL), uma base de documentação técnica (busca nos documentos com BM25) e uma API pública de artigos científicos (arXiv).

O projeto explora o ciclo completo de execução de um agente: seleção de ferramentas pelo modelo, execução controlada pelo código, retorno dos resultados ao modelo e geração de respostas fundamentadas nas fontes consultadas.

> **Projeto de portfólio:** todos os nomes de empresas, pessoas, modelos, preços e incidentes apresentados no cenário são fictícios. Os dados operacionais são sintéticos e reproduzíveis.

O projeto também aproveita aprendizados de um estudo anterior de RAG sobre transcrições. A estratégia de recuperação de documentos e o modelo de avaliação desse estudo serviram como referência para a construção da ferramenta de busca documental.

---

## Objetivo

Demonstrar a construção de um agente de IA capaz de combinar diferentes ferramentas para resolver problemas que exigem consulta a dados, recuperação de conhecimento e integração com serviços externos.

O foco está não apenas no funcionamento do tool calling, mas também nos aspectos de engenharia necessários para construir um sistema confiável:

- **Tool calling:** o modelo identifica quando precisa de uma ferramenta e seleciona qual utilizar.
- **Execution loop:** o código executa as ferramentas e devolve os resultados ao modelo.
- **Controle de execução:** limite de passos, validação de argumentos e tratamento de erros.
- **Segurança:** restrições de acesso ao banco de dados e execução controlada de operações.
- **Observabilidade:** rastreamento das chamadas, argumentos, latência, tokens e custos.
- **Evaluation:** testes com perguntas e respostas esperadas para medir precisão, seleção de ferramentas e comportamento do agente.

## Arquitetura funcional

O agente dispõe de quatro ferramentas, cada uma responsável por uma fonte ou capacidade específica.

| Ferramenta | Fonte | Responsabilidade |
|---|---|---|
| `buscar_docs` | Busca BM25 sobre `dados/docs/*.md` | Recuperar informações de runbooks e políticas, identificando arquivo e seção de origem. |
| `consultar_banco` | SQLite (`dados/plataforma.db`) | Consultar informações operacionais por meio de SQL, com restrições de segurança. |
| `calcular` | Expressões aritméticas | Executar cálculos de forma determinística, sem depender da capacidade matemática do modelo. |
| `buscar_artigos` | API pública da arXiv | Pesquisar artigos científicos sem necessidade de chave de API. |

### Fluxo de execução

1. O usuário envia uma pergunta.
2. O modelo interpreta a solicitação e decide se precisa utilizar uma ou mais ferramentas.
3. O agente valida os argumentos e executa a ferramenta selecionada.
4. O resultado da execução retorna ao modelo.
5. O modelo pode utilizar o resultado, solicitar outra ferramenta ou formular a resposta final.
6. O sistema registra o trace da execução para análise posterior.

O loop possui limite de seis passos e contempla tratamento de erros, evitando execuções indefinidas.

---

## Cenário e dados

O ambiente simula uma plataforma de operação de modelos de linguagem, com informações sobre serviços, chamadas, deploys, avaliações e incidentes.

Os dados são gerados por `src/gerar_dados.py`, utilizando uma semente fixa para garantir reprodutibilidade.

### Banco de dados

Arquivo: `dados/plataforma.db`

Tabelas:

- `modelos`
- `servicos`
- `chamadas`
- `deploys`
- `avaliacoes`
- `incidentes`

A tabela `chamadas` contém aproximadamente 60 mil registros, distribuídos ao longo de seis meses.

### Cenários operacionais

O conjunto de dados contém padrões intencionais utilizados para testar a capacidade do agente de investigar situações e identificar problemas:

**1. Erros de limite de requisições**

O modelo `atlas-medio` apresenta aproximadamente 26% de erros HTTP 429 em dias úteis, entre 9h e 11h, contra aproximadamente 2% no restante do período.

**2. Regressão após atualização de prompt**

A versão v3 do prompt de atendimento, utilizada entre 3 e 10/11/2026, apresenta nota de avaliação próxima de 70, contra 84 da versão v2. A taxa de erros de ferramenta também aumenta, de aproximadamente 1% para 7%. A versão anterior foi restaurada em 10/11.

**3. Estouro de orçamento**

O serviço `copiloto_vendas` ultrapassa o orçamento em dezembro devido ao aumento da quantidade de tokens consumidos por chamada.

### Base documental

O diretório `dados/docs/` contém quatro runbooks elaborados manualmente:

- Limites de requisições.
- Política de orçamento.
- Checklist de deploy de prompts.
- Classificação de severidade de incidentes.

Esses documentos representam a fonte de verdade da ferramenta de recuperação documental.

---

## Decisões de engenharia

### 1. Dados sintéticos e reprodutibilidade

Os dados são gerados por script, com semente fixa e sem utilização de informações de pessoas reais.

Os preços e demais indicadores financeiros são fictícios e não representam tabelas comerciais de provedores.

### 2. Provedor de LLM intercambiável

A integração com modelos é desacoplada da lógica do agente.

O cliente utiliza uma interface compatível com a API da OpenAI, permitindo trocar o provedor por configuração, sem alterar o código de execução.

O arquivo `config.toml` define:

- `base_url`
- Nome do modelo.
- Variável de ambiente utilizada para recuperar a chave de API.

Provedores considerados:

- Groq: experimentação com modelos disponíveis no plano gratuito.
- DeepSeek.
- OpenAI.

### 3. Provedor de embeddings intercambiável

A arquitetura permite utilizar OpenAI (`text-embedding-3-small`), seguindo a experiência do projeto anterior de RAG, ou um modelo local gratuito.

A implementação atual de `buscar_docs` utiliza BM25, sem embeddings, devido ao tamanho reduzido da documentação. A possibilidade de substituição fica isolada no módulo de busca.

### 4. Agente implementado sem framework

O loop de execução foi desenvolvido manualmente antes da adoção de qualquer framework de agentes.

A decisão permite controlar diretamente o ciclo de tool calling, as validações, os limites de execução e o tratamento de erros.

### 5. Segurança na execução de ferramentas

As operações são executadas por código controlado, e não diretamente pelo modelo.

Entre as restrições implementadas estão:

- Consultas exclusivamente `SELECT`.
- Banco SQLite em modo somente leitura.
- Allowlist de tabelas.
- Limite de linhas retornadas.
- Limite de tempo de execução.
- Cálculos aritméticos sem utilização de `eval`.

### 6. Seleção de modelos

Os testes iniciais foram realizados com modelos disponibilizados pelo Groq e com DeepSeek.

Modelos da família SWE, da Cognition, não foram incluídos como opção porque sua disponibilidade em API gratuita não foi verificada.

---

## Avaliação

A avaliação utiliza um conjunto de perguntas com respostas esperadas, permitindo verificar não apenas se o agente responde, mas também se utiliza corretamente as ferramentas disponíveis.

As perguntas estão organizadas em diferentes categorias:

- Consultas operacionais.
- Recuperação documental.
- Perguntas que combinam diferentes fontes.
- Cálculos.
- Pesquisas de artigos científicos.
- Recusas de operações não autorizadas.

A avaliação considera:

- Correção da resposta.
- Seleção e utilização das ferramentas adequadas.
- Quantidade de passos executados.
- Comportamento diante de erros.
- Respeito às restrições de execução.

As respostas esperadas são verificadas por SQL, para consultas ao banco, ou por trechos dos runbooks, para recuperação documental.

A proposta também prevê comparar o comportamento do agente com uma implementação baseada exclusivamente em RAG.

### Resultados experimentais

Os resultados abaixo representam execuções reais realizadas em 25 e 26/12/2026. Não representam uma garantia de desempenho em execuções futuras.

| Execução | Provedor | Resultado |
|---|---|---|
| 1 | Groq | 14/15 aprovadas |
| 2 | Groq | 23/24 avaliadas; 6 execuções perdidas por erros de API |
| 3 | Groq | 14/15 aprovadas |
| 4 | Groq | 14/14 aprovadas |
| 5 | DeepSeek | 15/15 aprovadas |
| 6 | DeepSeek | 17/17 aprovadas |

**Aprendizado importante: a qualidade do contexto fornecido ao modelo influencia diretamente a confiabilidade das consultas geradas.**

Durante os primeiros testes, o agente apresentou dificuldade recorrente em identificar corretamente o intervalo de horário de pico em uma consulta SQL.

O modelo utilizava um filtro incorreto e retornava uma taxa de 3,37%, enquanto o resultado esperado era 1,95%.

A falha ocorreu em duas das três primeiras execuções.

A correção foi realizada na estrutura dos dados: foram adicionadas as colunas `hora`, `dia_util` e `em_horario_pico` à tabela `chamadas`, acompanhadas de comentários explicativos no schema disponibilizado ao modelo.

Após a alteração, a quarta execução apresentou 14 de 14 respostas aprovadas, incluindo a pergunta que apresentava a falha.

Esse experimento reforçou a importância de projetar schemas e contextos considerando não apenas a estrutura dos dados, mas também a capacidade do modelo de interpretá-los corretamente.

### Resultados com DeepSeek

A quinta execução, utilizando `deepseek-flash`, apresentou 15 de 15 respostas aprovadas.

- Tokens de entrada: 88.663.
- Tokens de saída: 7.292.
- Custo estimado: US$ 0,02 a US$ 0,035.

Na sexta execução, após a inclusão da ferramenta `buscar_artigos`, foram obtidas 17 de 17 respostas aprovadas.

- Tokens de entrada: 115.199.
- Tokens de saída: 8.820.
- Custo estimado: US$ 0,02 a US$ 0,05.

Os custos são estimativas baseadas nos preços registrados em `config.toml`.

### Limitações da avaliação

A avaliação da ferramenta de artigos científicos verifica se a resposta cita um título retornado pela API, mas não valida a precisão semântica do resumo do artigo.

Além disso, os resultados atuais ainda não permitem estabelecer uma medida robusta de confiabilidade estatística. São necessárias execuções repetidas para avaliar a variabilidade das respostas e a consistência do comportamento entre modelos.

Os erros HTTP 429 relacionados às cotas dos provedores são tratados separadamente das falhas funcionais do agente.

---

## Estrutura do projeto

```text
agente_piloto/
├── config.toml
├── dados/
│   ├── plataforma.db
│   ├── avaliacao.jsonl
│   └── docs/
│       ├── runbook_limite_requisicoes.md
│       ├── politica_orcamento.md
│       ├── checklist_deploy_prompt.md
│       └── severidades_incidentes.md
├── docs/
│   └── estudo_de_caso.md
├── saidas/
├── src/
│   ├── gerar_dados.py
│   ├── llm.py
│   ├── ferramentas.py
│   ├── busca_docs.py
│   ├── buscar_artigos.py
│   ├── agente.py
│   └── avaliar.py
└── tests/
    ├── test_agente.py
    ├── test_avaliar.py
    ├── test_busca_docs.py
    ├── test_buscar_artigos.py
    ├── test_ferramentas.py
    └── test_llm.py
```

---

## Como executar

### 1. Gerar os dados

```bash
cd agente_piloto

python3 src/gerar_dados.py
```

### 2. Configurar o provedor

Configure o `config.toml` com o provedor, o modelo e a variável de ambiente correspondente à chave de API.

Exemplo de variável de ambiente para Groq:

```bash
export GROQ_API_KEY="sua-chave"
```

### 3. Testar o tool calling

```bash
uv run --with openai python src/teste_groq_tools.py
```

### 4. Executar a avaliação

```bash
python src/avaliar.py
```

---

## Estado atual

**Última atualização: 26/12/2026**

### Implementado

- [x] Geração de dados sintéticos e banco SQLite reproduzível.
- [x] Quatro runbooks documentais.
- [x] Configuração intercambiável de provedores.
- [x] Cliente de LLM em `src/llm.py`.
- [x] Testes de tool calling com modelos do Groq.
- [x] Ferramenta `consultar_banco`, com restrições de segurança.
- [x] Ferramenta `calcular`, sem utilização de `eval`.
- [x] Loop de execução do agente com limite de seis passos.
- [x] Tratamento de erros e retorno ao modelo.
- [x] Trace das execuções salvo em `saidas/`.
- [x] Busca documental com BM25 e identificação de fonte.
- [x] Integração com a API da arXiv.
- [x] Avaliação automatizada com perguntas de diferentes categorias.
- [x] Estudo de caso documentado em `docs/estudo_de_caso.md`.

### Testes e cobertura funcional

- 77 testes automatizados no total, incluindo testes sem chamadas externas.
- Execuções reais com Groq e DeepSeek.
- Validação da integração com a API da arXiv utilizando resposta gravada e chamada real.
- Avaliação de consultas SQL, recuperação documental, cálculos, pesquisas e recusas.

### Próximos passos

- [ ] Publicar a demonstração em FastAPI, que já roda localmente.
- [ ] Realizar novas execuções da avaliação para medir variabilidade e consistência.
- [ ] Ampliar a quantidade de perguntas por modelo.
- [ ] Confirmar o nome comercial e a identificação definitiva do modelo DeepSeek utilizado.
- [ ] Revisar limites de utilização e preços dos provedores.
- [ ] Validar os limites operacionais da API da arXiv.

---

## Aprendizados

Este projeto explora uma questão central no desenvolvimento de aplicações com IA: **um agente funcional precisa de muito mais do que um bom modelo de linguagem.**

A confiabilidade depende da combinação entre modelo, contexto, ferramentas, contratos de execução, validações e mecanismos de avaliação.

Alguns dos principais aprendizados até aqui:

- Tool calling exige controle explícito do ciclo de execução.
- Schemas e descrições das ferramentas influenciam diretamente as decisões do modelo.
- Consultas SQL geradas por LLM precisam de validação e restrições de segurança.
- A recuperação documental deve ser adequada ao volume e à natureza dos documentos.
- Avaliações automatizadas ajudam a identificar falhas que não aparecem em testes pontuais.
- Resultados de uma única execução não são suficientes para demonstrar confiabilidade.
- Custos, latência e limites dos provedores também fazem parte da engenharia do agente.

**Agente Piloto é um estudo prático de AI Engineering, explorando a construção de agentes com ferramentas, integração de sistemas, segurança e avaliação de qualidade.**
