## O que muda

Parte da fase D do [plano de evolução](../EVOLUCAO.md) que não depende do login do Google: a tela de Mensagens, no lugar do Outreach antigo.

> **Depende do #22, #23 e #24.** Faça o merge nessa ordem. Até lá, o diff aqui mostra os quatro.

- Listas Prontas, Sem e-mail, Enviadas e Descartadas.
- Destinatário, assunto e texto editáveis na tela. Trocar de mensagem não perde o que você escreveu.
- `1` abre o Gmail com o texto da tela, `e` marca como enviada, `2` descarta, `z` desfaz. Abrir no Gmail não marca como enviada.
- Link para baixar o CV que vai anexo.
- "Já enviei" guarda o texto antes de marcar; se não salvar, não marca. Mensagem enviada não pode mais ser editada.
- Desfazer volta um passo só: antes, desfazer "Responderam" apagava a data do envio. Também mantém a data do contato anterior com a empresa, para respeitar os 60 dias.
- As mensagens na página da empresa abrem aqui.

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 460 passaram
- [x] `npm test` (23 passaram) e `npm run build`
- [x] Na tela, com uma cópia dos dados: marcar, desfazer, abrir o Gmail (parou no login), baixar o CV, celular

## O que não foi coberto / riscos

- Rascunho no Gmail com o CV anexado, envio pela tela e detecção de respostas ainda não existem: precisam da sua autorização no Google.
- O conteúdo aparecendo no Gmail logado precisa ser conferido por você.
- A tela antiga continua em `/outreach`, com o desfazer antigo.

## Migrations

Nenhuma.
