# Política de orçamento de custo por serviço

Documento fictício, criado para o projeto agente_piloto. Os valores são inventados.

## Regra geral

Cada serviço tem um orçamento mensal de custo de API, definido pela equipe responsável e
registrado na tabela `servicos`. O custo é a soma de `custo_usd` das chamadas do mês.

## Alertas

- Em 80% do orçamento: a equipe responsável recebe um alerta e revisa o uso do mês.
- Em 100%: novos deploys que aumentem o consumo ficam bloqueados até aprovação de quem
  gerencia o orçamento da plataforma.
- Acima de 100%: a equipe responsável apresenta, em até dois dias úteis, um plano com uma das
  opções: reduzir o volume, trocar para um modelo mais barato em tarefas que aceitem qualidade
  menor, ou pedir aumento de orçamento com justificativa.

## Aumento de consumo sem deploy

Um aumento de tokens por chamada sem nenhuma mudança de código costuma ser de contexto
crescendo: histórico de conversa mais longo, documentos maiores no prompt, ou uma nova
ferramenta retornando respostas grandes. Verifique `tokens_entrada` antes de concluir que o
modelo ficou mais caro.

## Revisão

O orçamento é revisado todo mês, no primeiro dia útil, com base no fechamento do mês anterior.
