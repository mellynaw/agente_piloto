# Runbook: erros 429 (limite de requisições do provedor)

Documento fictício, criado para o projeto agente_piloto. Os valores são inventados.

## Quando se aplica

Quando uma chamada volta com status `erro_429`. O provedor recusou a requisição porque o
limite por minuto da conta foi atingido.

## O que fazer

1. Retry com espera exponencial: até 3 tentativas, esperando 2 s, 4 s e 8 s entre elas.
   Não repita a chamada imediatamente.
2. Se a taxa de 429 do modelo passar de 5% por 30 minutos seguidos, abra um incidente SEV3
   (ver `severidades_incidentes.md`).
3. Para tarefas que não são críticas para o cliente, desvie para o modelo secundário
   (`atlas-pequeno`) enquanto a taxa estiver alta. Não desvie tarefas de atendimento ao cliente
   sem aprovação da equipe de suporte.
4. Reduza a concorrência do serviço afetado até a taxa voltar abaixo de 2%.

## Padrão conhecido

O `atlas-medio` teve picos de 429 em dias úteis, entre 9h e 11h, durante o segundo semestre de
2026. Fora desse horário a taxa ficou perto de 2%. Antes de qualquer mudança permanente,
verifique o histórico da tabela `chamadas` para confirmar se o padrão continua.

## Não fazer

- Não aumentar o número de tentativas além de 3. Isso piora o pico e gera custo sem resultado.
- Não trocar o modelo principal de um serviço sem passar pelo checklist de deploy de prompt
  (ver `checklist_deploy_prompt.md`), mesmo que seja só temporário.
