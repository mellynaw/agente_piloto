# Checklist de deploy de versão de prompt

Documento fictício, criado para o projeto agente_piloto. Os valores são inventados.

## Antes do deploy

1. Rode a avaliação da nova versão no conjunto fixo de 40 perguntas do serviço.
2. Compare a nota média com a versão ativa. Se a nova versão tiver nota mais baixa em mais de
   5 pontos, o deploy não acontece. Registre o motivo e volte para a análise do prompt.
3. Confirme que a taxa de `erro_ferramenta` no conjunto de avaliação não passa do dobro da
   versão ativa.
4. Peça aprovação de uma segunda pessoa do time de engenharia de IA. Quem escreveu o prompt
   não aprova o próprio deploy.

## Durante o deploy

5. Libere a nova versão para 10% das chamadas por 48 horas (canary).
6. Acompanhe a nota de avaliação e a taxa de `erro_ferramenta` nesse período, com amostras
   ao menos a cada três dias.

## Critérios de rollback

Reverta para a versão anterior se, durante o canary:

- a nota cair mais de 5 pontos em relação à versão ativa;
- a taxa de `erro_ferramenta` passar de 2x a da versão ativa;
- houver incidente de severidade SEV1 ou SEV2 ligado à versão.

O rollback é registrado na tabela `deploys` com status `rollback`, indicando quem aprovou a
reversão.

## Histórico recente

Em novembro de 2026, a versão v3 do prompt de atendimento foi liberada. A nota de avaliação caiu
para a faixa de 70, e a taxa de erro de ferramenta subiu de cerca de 1% para cerca de 7%. A v3
foi revertida para a v2 em 10/11. Esse caso motivou a regra de comparação de nota antes do
deploy (passo 2).
