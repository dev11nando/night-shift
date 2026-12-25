## O que muda

Banco de respostas para os formulários de candidatura: você responde uma vez e vale para todas as vagas.

**Página Respostas (painel)**
- 23 assuntos que se repetem nos formulários (pretensão, última remuneração, inglês, formação, senioridade, parentesco, indicação, presencial...). Os padrões vieram das perguntas reais de 56 vagas abertas do Greenhouse.
- O que já está no CV e no profile entra sozinho (pretensão conforme o nível da vaga, inglês, formação, estado). O resto fica em branco até você responder; nada é presumido.
- Guardado só no banco local (`form_answers`).

**Preenchimento assistido**
- Agora preenche listas de seleção do Greenhouse (react-select), `<select>` comum e grupos de opções com título.
- Só escolhe quando **uma** opção corresponde com certeza; na dúvida, deixa para você. Faixas salariais e de anos são interpretadas.
- `apply --job` funciona para qualquer vaga do Greenhouse, Lever ou Ashby: sem CV definido pelos documentos, usa o CV fixo do tipo da vaga.

**Cola**
- Botão no cartão (tecla `r`) das vagas do Greenhouse: as perguntas do formulário com a sua resposta e botão de copiar. Serve para candidatar no seu navegador, como no BTG, que bloqueia navegador automatizado.
- Responder uma pergunta em branco ali salva no banco. Se a opção responde o assunto todo ("No" para parentesco), vale para todas as empresas; senão, só para aquela pergunta.

**Correções no preenchimento que já existia**
- "Informe o e-mail de quem te indicou" recebia o seu e-mail. Perguntas condicionais ("Se sim, ...") não são mais preenchidas.
- Termo de consentimento era confundido com "cidade". Aceite de termos agora nunca é preenchido.
- Laudo/CID, acessibilidade e "Étnico/Racial" entram na lista de sensíveis, que nunca são preenchidos nem guardados.
- "Empresa atual ou última" usa a última empresa do CV; "Empresa atual" sozinha continua em branco.

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 389 passaram
- [x] Cobertura das perguntas obrigatórias não pessoais nos 56 formulários reais: 57% só com CV e profile; 86% com respostas de exemplo em todos os assuntos.
- [x] Prévia no navegador (sem enviar) em C6, Stone, Getnet e XP com respostas de exemplo. Na Getnet, sobraram 3 campos obrigatórios (CPF, deficiência e proteção de dados).
- [x] `night-shift apply --preview --job` numa vaga da Getnet ainda sem nota, com o banco real.
- [x] Páginas Respostas e Cola (vaga do BTG) abertas no navegador, sem erros no console.

## O que não foi coberto / riscos

- Nenhum envio real foi feito; captcha e envio continuam com você.
- Lever e Ashby foram testados só com formulários locais: não havia vaga aberta deles na fila. Perguntas de rádio sem título no formato padrão ficam para você.
- A resposta geral de parentesco e indicação vale para todas as empresas; exceções precisam ser mudadas no formulário.
- Gupy ainda não tem preenchimento nem cola.

## Migrations

- `e8b4c6a1f0d7`: tabela `form_answers`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
