## O que muda

Fase A do [plano de evolução](../EVOLUCAO.md): API JSON e a **Mesa**, a tela nova em React para decidir vaga por vaga. O painel antigo continua igual.

**Mesa (`/app/`)**
- Lista à esquerda; à direita, a vaga com motivo da nota, alertas, CV, carta, perguntas do formulário e descrição.
- Teclado: `1` abre a vaga, `e` marca como enviada, `h` adia, `2` descarta, `z` desfaz, `j`/`k` andam. Decidiu, a próxima entra sozinha.
- Abrir a vaga **não** marca como enviada: só o "Já enviei" faz isso.
- Responder uma pergunta em branco ali salva no banco de respostas.
- Mostra quantas vagas esperam nota e o andamento da busca.

**Adiar (novo)**
- A vaga some da fila (na Mesa e no painel antigo) e volta às 8h do dia escolhido: amanhã, segunda ou em 15 dias.

**API (`/api`)**
- Lista, detalhe, CV, formulário, decisão, respostas e busca. Nada nela envia candidatura.
- O painel inteiro só responde pelo endereço local, para um site de fora não conseguir ler suas respostas. Escrita na API exige um header próprio.
- A lógica da Cola e de salvar resposta saiu do `web/app.py` para `application/form_guide.py`, usada pelas duas telas.

**Correção**
- O painel respondia antes de gravar no banco: a tela podia reler dados velhos ou mostrar sucesso com a gravação falhando. Agora grava primeiro, nas duas interfaces.

**Front**
- Pasta `frontend/` (React, TypeScript, Vite). O `serve` compila na primeira vez e quando o código muda; sem Node, avisa e segue com o painel antigo.
- CI ganhou um job para testar e compilar o front.

**Documentos**
- `docs/EVOLUCAO.md`: o que dá para automatizar, com fontes, e as fases do sistema novo.
- `docs/ESCOPO.md`: corrigido que `gmail.compose` também permite enviar e-mail.

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 407 passaram
- [x] `npm test`: 7 passaram; `npm run build` ok
- [x] Mesa aberta no navegador com uma cópia do banco real (37 vagas): descartar, adiar, enviar e desfazer pelo teclado, tema escuro e largura de celular, sem erros no console.

## O que não foi coberto / riscos

- Nenhuma candidatura foi enviada nos testes.
- "Buscar" e "Parar" pela Mesa têm teste automático, mas não rodei uma busca real por ela.
- As perguntas do formulário aparecem só em vagas do Greenhouse. Gupy fica para a fase B (extensão).
- O tema claro usa as cores do painel, mas não foi conferido na tela.
- `fastapi` passa a exigir 0.121 ou mais (o lock já estava acima).

## Migrations

- `f7d2c9b4a1e6`: coluna `jobs.snoozed_until`.
