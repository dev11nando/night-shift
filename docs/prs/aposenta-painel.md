## O que muda

Fecha a fase E do [plano de evolução](../EVOLUCAO.md): o painel antigo sai e as telas novas passam a ser o painel.

> **Depende do #22, #23, #24, #25 e #26.** Faça o merge deles antes, nessa ordem. Até lá, o diff aqui mostra todos.

**O que só existia no painel antigo e foi para as telas novas**
- **Mercado:** tela própria, com a mediana por nível e contrato e as vagas com salário.
- **Mesa:** lista "Saíram do ar", assunto da carta e o resultado do `night-shift apply`, com os prints.
- **Candidaturas:** conversão por fonte e quantos e-mails tiveram resposta.
- **Motor:** situação da busca automática e o botão "Desligar tudo".
- **Menu:** número ao lado de Candidaturas (hora de cobrar ou próxima ação vencendo) e de Mensagens (prontas para enviar). Substitui a página Hoje.

**O que saiu**
- As páginas antigas e o código que só elas usavam. Os endereços antigos levam para a tela nova certa.
- As dependências `jinja2` e `python-multipart`. O painel também deixa de baixar o HTMX da internet.

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 444 passaram. São menos que antes porque os testes das páginas antigas saíram; as regras que valiam agora são testadas pela API.
- [x] `npm test` (28 passaram) e `npm run build`
- [x] Na tela, com uma cópia dos dados: endereços antigos, Mercado, conversão por fonte, vagas fora do ar, Motor

## O que não foi coberto / riscos

- **Não cliquei em "Desligar tudo" de verdade:** ele mexe na tarefa agendada do Windows, que não dá para copiar. O caminho está coberto por testes, com o desligamento simulado.
- **O painel agora depende do Node** para compilar a tela na primeira vez. Se o Node faltar depois, vale a última versão compilada.
- Não foram levados: filtro de nota mínima (a ordem por nota já resolve), a separação entre fila manual e automática (o `night-shift apply` continua usando) e a janela de ajuda dos atalhos (as teclas aparecem nos botões).

## Migrations

Nenhuma.
