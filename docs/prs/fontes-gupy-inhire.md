## O que muda

Mais vagas brasileiras entrando: Gupy completa e InHire (escopo §4).

**Gupy**
- Usa a API de busca do próprio portal, paginada (até 500 vagas por termo). Antes líamos só as 12 primeiras de cada termo na página. Se a API falhar, volta para a leitura da página, agora também com paginação.
- Termos de busca mais amplos (backend, java, IA, desenvolvedor...): antes eram só de Python. O filtro por regra corta o resto.
- Fora: bancos de talentos e vagas de outros sites. O contrato (CLT ou PJ) vem da própria Gupy.
- Nome da empresa: usa o da página de carreiras quando ele bate com o subdomínio; senão, o subdomínio.
- Correção: "Campinas, São Paulo" (cidade e estado) passava no filtro como se fosse a capital. Agora vira "Campinas, SP".

**InHire** (`ats: inhire` em `companies.yaml`)
- 29 empresas da lista ganharam job board (Cora, Dock, QI Tech, Olist, Neoway...).
- O `robots.txt` deles libera busca (links e trechos curtos) e pede que IA use o conteúdo só como referência. Por isso guardamos só título, local, modelo e link: **sem descrição e sem LLM** (`LINK_ONLY` em `domain/enums.py`).
- Essas vagas passam pelo filtro de título e aparecem na aba nova **Para conferir** da Fila, sem nota.

**Vagas que fecham saem da fila sozinhas**
- Greenhouse, Lever, Ashby e InHire devolvem a lista completa da empresa: o que some da lista é marcado como fechado (`jobs.closed_at`) e, se voltar, reabre com a mesma nota. Lista vazia ou com erro não fecha nada.
- Na Gupy, a busca não lista tudo e ainda mostra vaga encerrada. Por isso, abrimos o link das vagas que passaram no filtro e lemos o status oficial (`published` ou não), no máximo uma vez a cada 12 h e **antes** da nota do LLM. Empresa que saiu da Gupy (`&inactive`) é ignorada.
- Vaga republicada com outro id passa a apontar para o anúncio novo.
- Fila: aba **Fechadas** e etiqueta no cartão. Hoje: avisa quando a vaga de uma candidatura já saiu do ar.

**Repetidas**
- A mesma vaga republicada só com outro código no título ("Dev Kotlin - 13062036") é guardada uma vez.

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 330 passaram
- [x] `night-shift collect` no banco real (run #21): 1.999 coletadas, 1.166 novas, 86 passaram no filtro (56 da Gupy, 21 do Greenhouse, 9 do InHire). A Gupy foi de 12 para 433 vagas.
- [x] Depois dessa coleta, "banco de talentos" no título também passou a ser cortado; 3 vagas saíram.
- [x] Aba "Para conferir" aberta no navegador com o banco real; o link da vaga de backend da Cora abre a vaga certa.
- [x] Páginas do InHire com vagas abertas conferidas no navegador. Três estavam desativadas, embora a API ainda listasse vagas: Semantix e Toro saíram da lista, e a CAF passou a usar a página nova (Certta). As 4 vagas mortas saíram da fila; restaram 5 para conferir.
- [x] Fechadas, na run #22: 34 saíram da fila (23 dos sites das empresas, 11 da Gupy); a fila com nota foi de 64 para 37. Das 3 da Gupy sem resposta, 2 eram de empresas inativas (tratadas depois) e 1 é confidencial.

## O que não foi coberto / riscos

- As vagas novas ainda não têm nota: falta rodar a etapa do LLM.
- O InHire não avisa na API quando a empresa desativa a página: nesse caso, o link abre um aviso de "empresa inativa".
- Os links da Neoway redirecionam para a página da Trillia (nome novo) e podem cair na lista em vez da vaga.
- A API da Gupy não é documentada e já mudou de endereço uma vez, em outubro.
- Vaga da Gupy marcada como fechada não reabre sozinha.
- Vaga confidencial da Gupy exige login para abrir: não dá para conferir, então fica na fila.

## Migrations

- `c5f1a7d2e9b3`: `jobs.closed_at` e `jobs.open_checked_at`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
