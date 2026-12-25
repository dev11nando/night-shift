# Evolução do night-shift

Escrito em 25/12/2026. Mapa do que dá para automatizar e plano do sistema com front e back.
**Status: aprovado em 25/12/2026; fases A, B e C entregues (na B, falta testar Gupy e BTG no seu navegador). Da D, a tela de Mensagens existe; falta ligar o Gmail (rascunho com CV, envio e respostas), que precisa do seu login. Da E, falta editar o CV na tela e aposentar o painel antigo.** O escopo original continua em [ESCOPO.md](ESCOPO.md).

## 1. Onde estamos

20 PRs entre 21/11 e 25/12/2026: coleta e ranking → painel → carta e CV → agendamento →
aplicação assistida → outreach → funil → perfis por stack → painel novo → Gupy e InHire →
banco de respostas.

O banco em 25/12/2026:

| Etapa | Quantidade |
|---|---|
| Vagas coletadas | 2.628 |
| Passaram no filtro | 144 |
| Receberam nota | 65 |
| Nota 60 ou mais | 18 (6 ainda abertas) |
| Candidaturas enviadas | 1 |
| E-mails escritos | 31 (11 com destinatário) |
| E-mails enviados | 0 |

**Conclusão:** achar vaga já é automático. O gargalo é o caminho entre "vaga boa" e "enviado".
Mais fontes ou mais IA não mudam esse número; diminuir o trabalho por envio muda.

## 2. O que dá para fazer sozinho

### Sozinho, sem você

| Tarefa | Situação |
|---|---|
| Coletar, filtrar, remover repetidas, ver se a vaga fechou | Pronto |
| Dar nota, escolher o CV do tipo da vaga, escrever carta e e-mail | Pronto (usa o limite do plano Claude) |
| Responder perguntas repetidas de formulário | Pronto, depende das suas respostas |
| Criar o rascunho no Gmail com o CV anexado | Possível, falta fazer |
| Perceber resposta, recusa ou convite no e-mail e propor a mudança no funil | Possível, falta fazer |
| Lembrar de cobrar e montar material de entrevista | Possível, em parte pronto |

### Preparado pelo sistema, com o seu clique

| Tarefa | Por que precisa de você |
|---|---|
| Enviar em Greenhouse, Lever e Ashby | A API de candidatura exige uma chave da **empresa** [1][2][3]. Sobra o formulário público, que tem captcha (medido em 21/11/2026, ESCOPO §13) |
| Enviar na Gupy | Exige o seu login e tem perguntas por vaga. Os termos proíbem passar o acesso a terceiros [4]; não achamos cláusula que cite robôs |
| CPF, raça, gênero, deficiência, saúde, termos de consentimento | Dado sensível ou declaração sua. O sistema não preenche nem guarda |
| Enviar e-mail para empresa | Tecnicamente dá para automatizar. **Escolha nossa** manter aprovação por mensagem: sai no seu nome e não tem como desfazer |

### Fora

| Tarefa | Motivo |
|---|---|
| Qualquer automação no LinkedIn | A regra proíbe robôs e extensões, com restrição de conta [5] |
| Resolver captcha ou contornar bloqueio | O sistema não faz isso |
| Candidatura em massa | Rende menos por envio (abaixo) e queima seu nome nas empresas |

### Volume ou qualidade?

São dados de empresas que vendem ferramentas de vaga, e correlação não prova causa:

- Huntr, 3º tri 2026: quem fez mais de 100 candidaturas teve 2,4% de entrevistas por envio;
  quem fez de 11 a 20 teve 8,0%. Site da própria empresa rendeu mais que agregador
  (6,2% contra 4,9%, comparando as mesmas pessoas). Cerca de 2 em cada 3 primeiras propostas
  vieram em até 50 candidaturas [6].
- Kickresume: 204 envios reais; currículo genérico de IA teve 10% de resposta, e o adaptado
  à vaga, 18%. Amostra pequena (51 por versão) [7].

Meta sugerida: **poucas candidaturas boas toda semana**, não centenas.

## 3. Gmail: o que mudou no nosso entendimento

- O Google tem um **modo pessoal** para app de um único usuário: sem verificação e sem tela de
  "app não verificado" [8]. O limite de 7 dias do token vale para app externo em teste [9].
  Falta confirmar na prática que o token do modo pessoal dura.
- **Correção do ESCOPO §3 e §11:** a permissão `gmail.compose` também **permite enviar** [10].
  "Nunca enviar sozinho" não é garantido pela permissão; precisa ser garantido no código, com
  teste. Ler respostas exige também `gmail.readonly`, que dá acesso a toda a caixa. O sistema
  deve buscar só mensagens ligadas às empresas do funil.
- Trocar a senha do Google derruba o token com permissão de Gmail [9].

## 4. O sistema novo

### Princípio

A tela principal deixa de ser um relatório e vira uma **mesa de trabalho**: uma vaga por vez,
com tudo pronto ao lado, e a próxima entra sozinha quando você decide.

### Telas

| Tela | O que faz | Substitui |
|---|---|---|
| **Mesa** | Lista à esquerda, vaga à direita; candidatar, adiar ou descartar pelo teclado | Hoje, Fila, Cola |
| **Candidaturas** | Quadro de arrastar, com linha do tempo, anotações e próxima ação por vaga | Funil |
| **Mensagens** | E-mails a aprovar, enviados e respostas recebidas | Outreach |
| **Empresas** | Tudo de uma empresa: vagas, e-mails, contatos | (nova) |
| **Meu perfil** | CVs, respostas e preferências, editados pela tela | Respostas e arquivos YAML |
| **Motor** | Buscas ao vivo, histórico, erros e fontes | Ao vivo |

A triagem do Linear é a referência da Mesa: aceitar, recusar ou adiar com uma tecla, e o item
adiado volta na data escolhida [11].

### Arquitetura

```
 navegador ── front (React + TypeScript + Vite) ──┐
                                                  ├── /api (FastAPI, JSON) ── casos de uso ── SQLite
 extensão do Chrome (preenche no seu navegador) ──┘            │
                                                               └── worker: busca, notas, e-mail
```

- **Continua local e com SQLite.** Um usuário não precisa de nuvem, login ou Postgres.
- **O domínio e os adapters ficam.** Muda a borda: o `web/app.py` hoje devolve HTML e passa a
  ter uma API JSON ao lado. A montagem das dependências sai do `cli.py` (933 linhas) para um
  módulo usado pela CLI, pela API e pelo worker.
- **React + TypeScript** pela Mesa: seleção, teclado, arrastar e atualização ao vivo na mesma
  tela. Custo: Node instalado e uma segunda suíte de testes. O `serve` compila o front
  quando o código muda e o FastAPI o serve; para usar, segue um comando só.
- **Extensão própria** no lugar do navegador do robô: roda no seu Chrome, já logado, e você
  envia. É o único caminho que vemos para a Gupy e talvez para o BTG.
- **Segurança:** respostas e CV saem por essa API, então ela só atende em 127.0.0.1, confere o
  Host e só aceita escrita com um header próprio. A extensão tem rotas próprias que só atendem a
  origem dela (id fixo pela chave do manifesto), então não precisa de token nem de pareamento.

### Fases (um PR cada)

| Fase | Entrega | Pronto quando |
|---|---|---|
| **A. API e Mesa** | `/api`, projeto `frontend/`, tela Mesa em `/app` com adiar | Você tria e abre a candidatura só pela Mesa |
| **B. Extensão** | Preenche Greenhouse e Gupy no seu Chrome e avisa o funil | Uma candidatura real em cada uma, enviada por você |
| **C. Candidaturas e Empresas** | Quadro de arrastar, linha do tempo, próxima ação | O Funil antigo pode sair |
| **D. Mensagens** | Rascunho com CV no Gmail, envio com seu clique, respostas detectadas | Uma resposta real aparece sozinha na tela |
| **E. Perfil e Motor** | Editar CV, respostas e preferências na tela; ao vivo novo | Nenhum YAML editado à mão; painel antigo removido |
| **F. Entrevistas** | Material por vaga e contatos do LinkedIn (arquivo exportado por você) | — |

O painel atual segue funcionando até a fase E. A extensão vem cedo porque ataca o gargalo.

### Riscos a testar primeiro

Resultado em 25/12/2026, no Chromium 159: 1 e 2 **funcionam** (testes em
`tests/test_extension.py` e prévia em 5 formulários reais). O 3 continua aberto.

1. **Extensão falando com o PC.** O Chrome passou a pedir permissão para sites acessarem o
   localhost [12]. A documentação de extensões prevê acesso via `host_permissions` [13], mas há
   relatos conflitantes. A fase B começa com um protótipo só disso.
2. **Anexar o CV pela extensão.** Parece viável, não confirmado; o plano B é arrastar o PDF.
3. **Formulário da Gupy.** Fica atrás do login; só dá para mapear com você logado.

## Fontes

1. [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html)
2. [Lever Postings API](https://github.com/lever/postings-api/blob/master/README.md)
3. Ashby: [envio](https://developers.ashbyhq.com/reference/applicationformsubmit) e [chaves](https://developers.ashbyhq.com/reference/authentication)
4. [Termos da Gupy para candidatos](https://www.gupy.io/termos-de-uso-recrutamento-e-selecao-candidatos)
5. [LinkedIn: software proibido](https://www.linkedin.com/help/linkedin/answer/a1341387) (lido pelo subagente)
6. [Huntr, 3º tri 2026](https://huntr.co/research/job-search-trends-q3-2026)
7. [Kickresume, experimento](https://www.kickresume.com/en/press/job-application-experiment/)
8. [Google: quando a verificação não é necessária](https://support.google.com/cloud/answer/13464323)
9. Google: [público do app](https://support.google.com/cloud/answer/15549945) e [validade dos tokens](https://developers.google.com/identity/protocols/oauth2)
10. [Permissões da Gmail API](https://developers.google.com/workspace/gmail/api/auth/scopes)
11. [Linear: triagem](https://linear.app/docs/triage)
12. [Chrome: acesso à rede local](https://developer.chrome.com/blog/local-network-access)
13. [Chrome: rede em extensões](https://developer.chrome.com/docs/extensions/develop/concepts/network-requests)
