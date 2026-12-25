## O que muda

Primeira parte da fase E do [plano de evolução](../EVOLUCAO.md): ajustar o sistema pela tela, sem abrir YAML.

> **Depende do #22 e do #23.** Faça o merge deles antes, nessa ordem. Até lá, o diff aqui mostra os três.

**Meu perfil (`/app/#/perfil`)**
- Respostas dos formulários: primeiro o que falta responder. Salva ao sair do campo.
- Preferências: níveis, modelo, contrato, níveis por tipo de vaga, pretensão, cidades e palavras do filtro.
- Salvar muda só o que você mexeu no `profile.yaml`, mantém os comentários e guarda a versão anterior em `config/profile.bak.yaml`.
- Ao salvar, o filtro roda de novo nas vagas abertas sem decisão e a tela diz quantas voltaram e quantas saíram. As notas ficam, então não gasta o seu plano.
- Links para abrir os CVs em PDF.

**Motor (`/app/#/motor`)**
- Etapas, registro e notas da busca atual, e o histórico das últimas 20 com os erros.

**Menu**
- "Respostas" e "Ao vivo" agora são estas telas. O painel antigo segue em "Painel antigo".

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 449 passaram
- [x] `npm test` (18 passaram) e `npm run build`
- [x] Na tela, com uma cópia dos dados: bloquear uma palavra e voltar atrás deixou o `profile.yaml` idêntico ao original

## O que não foi coberto / riscos

- **Na primeira vez que você salvar, umas 6 vagas a mais devem sair:** são antigas, de C# e Java pleno, que entraram antes das suas regras atuais.
- Editar o texto do CV na tela ainda não existe.
- Não vi o Motor com uma busca rodando de verdade, só com o histórico.

## Dependência nova

`ruamel.yaml`, para gravar o YAML sem perder comentários. O `uv run` instala sozinho.

## Migrations

Nenhuma.
