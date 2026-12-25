## O que muda

Segunda parte da fase E do [plano de evolução](../EVOLUCAO.md): editar os seis CVs pela tela.

> **Depende do #22, #23, #24 e #25.** Faça o merge deles antes, nessa ordem. Até lá, o diff aqui mostra todos.

**Editor (`Meu perfil → CVs → Editar`)**
- Edita tudo: topo, resumo, experiências, projetos, habilidades, cursos, formação e idiomas. Os itens de cada experiência mudam de ordem, entram e saem.
- Prévia do PDF ao lado, refeita quando você para de digitar. Diz se coube em uma página, se a letra diminuiu ou se algo ficou de fora.
- Salvar atualiza o YAML e o PDF juntos: se um falhar, o outro fica como estava. O nome do PDF não muda.
- Mantém os comentários do YAML e guarda a versão anterior em `config/<arquivo>.bak.yaml`.
- Desfazer logo depois de salvar. O que não foi salvo sobrevive a trocar de tela.
- Avisa quando português e inglês têm quantidades diferentes de itens.
- Se o arquivo mudou fora da tela, não grava por cima.

**Correção junto**
- O navegador podia abrir ou baixar um PDF antigo do CV, porque o nome é sempre o mesmo. Agora ele confere antes.

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 472 passaram
- [x] `npm test` (25 passaram) e `npm run build`
- [x] Na tela, com uma cópia dos dados: editar, reordenar, salvar e desfazer. Depois de desfazer, o texto do CV voltou igual; no YAML só mudaram quebras de linha.

## O que não foi coberto / riscos

- **Não traduz:** mudou o português, precisa mudar o inglês à mão. O aviso compara quantidades, não o texto.
- Telefone e LinkedIn são por arquivo: para trocar, edite os seis.
- Cartas já escritas não mudam quando você edita o CV.
- Ao salvar, linhas do YAML que você não mexeu podem ser quebradas em outro ponto. O conteúdo é o mesmo.

## Dependência nova

`pypdfium2`, para mostrar o PDF como imagem. O `uv run` instala sozinho.

## Migrations

Nenhuma.
