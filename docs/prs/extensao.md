## O que muda

Fase B do [plano de evolução](../EVOLUCAO.md): extensão do Chrome que preenche o formulário da vaga no seu navegador. Você confere e envia; ela nunca clica em enviar.

**Extensão (`extension/`)**
- Só entra na página quando você clica no ícone (ou `Alt+Shift+N`). Fora o Greenhouse, não tem acesso permanente a nenhum site.
- Preenche texto, listas (incluindo as do Greenhouse), opções e anexa o CV do tipo da vaga. Não troca o que você já escreveu.
- Mostra o que ficou faltando e o que só você responde (CPF, gênero, raça, deficiência, aceite de termos).
- Depois que você responde o resto, oferece guardar as respostas novas. Texto longo vem desmarcado, porque costuma falar da empresa.
- "Já enviei" marca a vaga; se a página mostra a confirmação, ela avisa.
- Reconhece a vaga pelo endereço e lembra dela na aba, porque na Gupy o endereço pode mudar ao candidatar. Vaga fora do night-shift também pode ser preenchida.

**API (`/api/extension`)**
- As respostas são decididas no seu PC, com as mesmas regras da Cola: a extensão só lê rótulos e escreve valores.
- Só atende a origem da nossa extensão (id fixo pela chave do manifesto).
- "Já enviei" não desfaz uma entrevista ou resposta já registrada.

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 425 passaram; os da extensão rodam num Chromium de verdade
- [x] Prévia **sem enviar** em 5 formulários reais (Getnet, C6, Stone, XP, Jusbrasil), com respostas de exemplo: 8 a 11 campos em 1 a 3 segundos. Na Getnet sobrou 1 obrigatória fora as pessoais.

## O que não foi coberto / riscos

- **Gupy não foi testada:** o formulário fica atrás do login. A leitura é genérica, então pode funcionar, mas precisa de você.
- **BTG não foi testado:** o site bloqueia navegador automatizado. No seu Chrome deve abrir normalmente.
- Testado no Chromium 159, não no Chrome instalado. O Chrome pode pedir permissão para acessar a rede local.
- Ao anexar o CV, o Greenhouse sobe o arquivo na hora, antes do envio.

## Migrations

Nenhuma.
