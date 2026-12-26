## O que muda

Fase F do [plano de evolução](../EVOLUCAO.md): preparar a entrevista e saber a quem pedir indicação.

**Entrevista**
- Em Candidaturas, o cartão tem **Preparar entrevista**. A IA lê a vaga e o seu CV e monta: o que a vaga procura, os temas para revisar, perguntas prováveis com dica e o que perguntar à empresa.
- **Não inventa experiência:** a IA só aponta itens do CV por número, e o texto que aparece é sempre o do CV. Tema que a vaga cobra e ela não achou no CV vai para "Para estudar antes". Dica que cita tecnologia fora do CV e da vaga é descartada.
- Só roda quando você clica (usa o limite do plano Claude) e fica salvo. Dá para sair da tela enquanto ela escreve.

**Contatos do LinkedIn**
- Em Meu perfil, você escolhe o `Connections.csv` que o próprio LinkedIn entrega. Nada acessa o LinkedIn.
- A Mesa, Candidaturas, Entrevista e Empresas mostram quem você conhece na empresa.
- Os contatos ficam só no banco local e nunca vão para a IA. O e-mail deles é ignorado. Dá para apagar tudo com um botão.

**Correção**
- Login do Claude vencido agora é reconhecido: a busca para com o aviso certo, em vez de falhar vaga por vaga.

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 465 passaram
- [x] `npm test` (32 passaram) e `npm run build`
- [x] Na tela, com uma cópia dos dados: importar contatos, material de uma vaga em português e de uma em inglês
- [x] O prompt, com o modelo Haiku, em duas vagas reais

## O que não foi coberto / riscos

- **O caminho completo pelo Claude CLI não rodou:** o login neste PC venceu. O material das vagas reais foi escrito pelo Haiku fora do painel, com o mesmo prompt, e passou pela mesma validação. Depois de `claude auth login`, vale preparar uma entrevista de verdade.
- O `Connections.csv` foi testado com um arquivo fictício no formato que conhecemos, não com um exportado de verdade.
- A empresa do contato é comparada pelo nome, então pode errar com nomes parecidos. Por isso a tela mostra a empresa como está no contato.

## Migrations

`d4a8f3b6c2e1`: cria as tabelas `interview_materials` e `contacts`. Roda sozinha ao abrir o painel.
