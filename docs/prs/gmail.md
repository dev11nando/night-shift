## O que muda

Fecha a fase D do [plano de evolução](../EVOLUCAO.md): enviar pelo Gmail com o CV anexado e ver a resposta no painel.

- **Ligar o Gmail** em Meu perfil, com passo a passo. Usa o modo pessoal do Google: sem verificação e sem vencer em 7 dias.
- **Enviar** mostra destinatário, conta e CV, e só envia quando você confirma. Também dá para criar o rascunho e terminar no Gmail; se você enviar por lá, o painel percebe.
- **Respostas** aparecem em Mensagens ao abrir a tela e a cada 5 minutos. Resposta automática e "não chegou" são separadas de resposta de verdade.
- Sem ligar o Gmail, tudo funciona como antes.

**Segurança**
- A permissão do Google (`gmail.compose`) deixa enviar, então a trava é no código: só o botão Enviar chega ao envio, e um teste falha se outro lugar tentar.
- Sai só o texto que você viu. Se ele não for igual ao salvo, o servidor recusa.
- Nunca envia duas vezes: se a internet cair no meio, o sistema confere no Gmail antes de tentar de novo.
- Leitura: a permissão (`gmail.readonly`) cobre a caixa toda, mas o código só abre as conversas dos e-mails que saíram daqui. Guarda remetente, data e o começo da resposta.
- O acesso fica em `secrets/`, fora do git e cifrado pelo Windows. "Desligar" apaga daqui e cancela no Google.

## Como foi testado

- [x] `uv run ruff check .` e `uv run ruff format --check .`
- [x] `uv run pytest`: 492 passaram
- [x] `npm test` (38 passaram) e `npm run build`
- [x] Na tela, com cópia dos dados e um Google simulado: ligar, confirmar, enviar, receber resposta, celular e tema escuro

## O que não foi coberto / riscos

- **Nada foi testado com o Google de verdade**, porque a autorização precisa ser sua. Primeiro teste sugerido: trocar o "Para" de uma mensagem pelo seu próprio e-mail, enviar e responder.
- Os nomes dos botões no Google Cloud podem ser um pouco diferentes do passo a passo.
- O modo pessoal é uma escolha definitiva do projeto no Google. Por isso, crie um projeto só para isto.
- Perceber respostas às **candidaturas** (vagas) não entrou: exigiria buscar na caixa de entrada.

## Migrations

`e9c2b7a4d1f6`: cinco colunas novas em `outreach` (conversa e resposta). Roda sozinha ao abrir o painel.
