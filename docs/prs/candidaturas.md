## O que muda

Fase C do [plano de evolução](../EVOLUCAO.md): acompanhar as candidaturas e ver tudo de cada empresa num lugar só.

> **Depende do #22 (extensão).** Este branch parte dele: faça o merge do #22 primeiro. Até lá, o diff aqui mostra os dois.

**Candidaturas (`/app/#/candidaturas`)**
- Quadro com Aplicadas, Resposta, Entrevista, Proposta e Recusadas. Arraste o cartão para mudar de etapa; `z` desfaz e tira a mudança do histórico.
- O painel do cartão tem etapa (para mudar sem arrastar), próxima ação com prazo, anotações e histórico numa linha do tempo só.
- Uma semana em Aplicadas sem próxima ação: o cartão avisa que é hora de cobrar.
- Vaga na fila ou descartada não entra no quadro por engano: a API recusa.

**Empresas (`/app/#/empresas`)**
- Lista com busca (sem depender de acento), primeiro as que têm candidatura e depois as com mais vagas.
- Cada empresa mostra vagas para o seu perfil, mensagens, contato público e a busca de recrutadores no LinkedIn.
- As vagas cortadas pelo filtro não aparecem.

**Mesa**
- Vaga aberta por link (`#/vaga/12`) mostra e decide aquela vaga, mesmo fora da lista.
- O funil antigo continua em `/funil` (conversão por fonte ainda só existe lá).

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 434 passaram
- [x] `npm test` (14 passaram) e `npm run build`
- [x] Na tela, com uma cópia dos dados: arrastar com mouse real e desfazer, painel, empresas, tema claro e escuro, celular

## O que não foi coberto / riscos

- No celular não dá para arrastar; use o campo Etapa.
- O desfazer some depois de 9 segundos. Corrigir um arrasto errado depois disso deixa as duas mudanças no histórico e pode inflar a conversão.

## Migrations

`b2e6d4c8f1a3`: duas colunas opcionais em `applications` (próxima ação e prazo). Roda sozinha ao abrir o painel.
