# Severidades de incidente

Documento fictício, criado para o projeto agente_piloto. Os valores são inventados.

## Definições

- SEV1: serviço principal fora do ar ou entregando respostas erradas a clientes, sem
  alternativa. Resposta em até 15 minutos; atualização a cada 30 minutos até a resolução.
- SEV2: degradação relevante de qualidade ou disponibilidade, com alternativa parcial.
  Resposta em até 1 hora.
- SEV3: problema contido, sem impacto direto no cliente, ou com alternativa disponível.
  Resposta no próximo dia útil.

## Registro

Todo incidente vai para a tabela `incidentes`, com início, fim, severidade, causa e horas até
resolver. A causa deve ser uma frase curta e objetiva. Incidentes com causa "regressão de
qualidade após deploy" geram revisão do checklist de deploy de prompt.

## Revisão

Incidentes SEV1 e SEV2 têm revisão escrita em até cinco dias úteis, sem buscar culpados. A
revisão aponta a causa raiz, o que detectou o problema e o que muda para evitar repetição.
