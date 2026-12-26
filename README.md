# night-shift

Sistema local que trabalha enquanto você dorme: coleta vagas, avalia o encaixe com seu perfil
usando um LLM (Claude Haiku pela sua assinatura, ou Ollama local), prepara o CV do tipo da vaga e
a carta para as melhores, separa o que dá para aplicar sozinho do que precisa de você e rascunha e-mails
de apresentação para empresas-alvo.

> Status: **Fase 8 (perfis de CV por stack)**. Veja o [escopo do MVP](docs/ESCOPO.md).

## Ideia em uma linha

`02:00` coleta → filtra → ranqueia → ajusta CV → aplica ou enfileira → rascunha outreach → `08:00` você revisa no painel.

## Setup (Windows)

Pré-requisito: [uv](https://docs.astral.sh/uv/) no PATH.

```powershell
uv sync                 # cria .venv com o Python gerenciado pelo uv e instala tudo
uv run night-shift init # cria config/*.yaml a partir dos exemplos + banco SQLite
uv run night-shift doctor
```

Depois do `init`, preencha `config/profile.yaml`, `config/cv_master.yaml` e `config/companies.yaml`.
Esses arquivos ficam **fora do git**.

> **Não use o Python da Microsoft Store** nem `python -m uv` (que força o Python de quem chamou).
> O Python da Store roda num pacote AppX que deixa os processos filhos escaparem do Job Object,
> e aí o `night-shift off` não consegue garantir que nada fique rodando. O projeto já fixa
> `python-preference = "only-managed"` e o `doctor` acusa se a venv estiver no Python errado.

### LLM

Padrão (`llm.provider: claude`): Claude Haiku pelo **Claude Code CLI**, com o login da sua
assinatura, sem chave de API. O consumo entra nos limites do seu plano.

```powershell
winget install Anthropic.ClaudeCode
claude auth login   # num terminal novo; repita se o painel avisar que o login venceu
```

Alternativa local (`llm.provider: ollama`): instale o [Ollama](https://ollama.com) e rode
`ollama pull qwen3:8b` e `ollama pull bge-m3`.

## Uso

```powershell
uv run night-shift run                 # coleta + filtro + similaridade + nota (pipeline da noite)
uv run night-shift run --time-budget 120   # nota por no máximo 120 min; o resto fica p/ depois
uv run night-shift collect             # só coleta e filtro (não precisa de LLM)
uv run night-shift rank --top 10       # só similaridade + nota
uv run night-shift rank --rescore      # reavalia vagas sem decisão (ex.: depois de mudar o prompt)
uv run night-shift docs -n 5          # carta para as melhores + CV do tipo da vaga
uv run night-shift docs --regenerate   # gera de novo para as vagas da fila (ex.: mudou o CV)
uv run night-shift serve --open        # painel em http://127.0.0.1:8765
uv run night-shift jobs -n 20          # melhores vagas avaliadas, no terminal
uv run night-shift db enrich           # extrai nível/contrato/salário de vagas antigas
uv run night-shift companies probe nubank stone   # descobre o ATS de uma empresa
```

### Mesa

`http://127.0.0.1:8765/app/`: lista à esquerda, vaga à direita com CV, carta e formulário, uma
decisão por tecla (`1` candidatar, `e` já enviei, `h` adiar, `2` descartar, `z` desfazer,
`j`/`k` andar). Precisa do [Node LTS](https://nodejs.org) instalado: o `serve` compila o front
na primeira vez e quando o código muda. Sem Node, vale a última versão compilada.

Para mexer no front: `night-shift serve` em um terminal e, em outro, na pasta `frontend/`,
`npm run dev`. Testes: `npm test`. O plano está em [docs/EVOLUCAO.md](docs/EVOLUCAO.md).

### Candidaturas e Empresas

Em **Candidaturas**, arraste o cartão quando a vaga mudar de etapa (`z` desfaz). Clique nele para
ver o histórico, anotar e definir a próxima ação com prazo. Uma semana sem resposta e sem próxima
ação, o cartão avisa que é hora de cobrar; o número no menu conta esses casos.
Em **Empresas**, cada empresa junta vagas, candidaturas, mensagens e contato.

### Entrevistas e contatos

No cartão da candidatura, **Preparar entrevista** monta os temas para revisar, perguntas prováveis e
o que perguntar à empresa, só com fatos do seu CV; o que a vaga cobra e você não tem aparece em
"Para estudar antes". Em **Meu perfil**, importe o `Connections.csv` do LinkedIn (você mesmo pede o
arquivo a eles) para ver quem conhece em cada empresa. Os contatos ficam só neste computador.

### Mensagens

E-mails para empresas sem vaga aberta. Ajuste o texto na tela, **Abrir no Gmail** (`1`), anexe o CV
(tem link para baixar), envie e aperte **Já enviei** (`e`). Nada sai sozinho.

Com o Gmail ligado (**Meu perfil → Gmail**, com o passo a passo), o botão vira **Enviar**: mostra para
quem vai, de qual conta e com qual CV, e só envia quando você confirma. As respostas, e o aviso de
que um e-mail não chegou, aparecem na própria tela. O acesso fica em `secrets/`, cifrado pelo Windows
e fora do git; o sistema só abre as conversas que começaram aqui.

### Meu perfil e Motor

Em **Meu perfil** ficam as respostas dos formulários, as preferências (níveis, modelo, pretensão,
palavras do filtro) e os CVs em PDF. Salvar as preferências atualiza o `config/profile.yaml` sem
apagar seus comentários, guarda a versão anterior em `config/profile.bak.yaml` e passa o filtro de
novo nas vagas abertas sem decisão, mantendo as notas. **Motor** mostra a busca ao vivo e o
histórico com os erros. **Mercado** traz os salários publicados nas vagas coletadas.

### Extensão do Chrome

Preenche o formulário da vaga no **seu** navegador, com o seu login. Você confere e envia.

1. Abra `chrome://extensions` e ligue o **Modo do desenvolvedor**.
2. **Carregar sem compactação** e escolha a pasta `extension/` deste projeto.
3. Com o painel aberto (`night-shift serve`), entre no formulário da vaga, clique no ícone do
   night-shift (ou `Alt+Shift+N`) e em **Preencher**.

Depois de responder o que faltou, abra o ícone de novo para guardar as respostas novas e marcar
a vaga como enviada. Campo pessoal e aceite de termos nunca são preenchidos nem guardados. Ao
anexar o CV, o Greenhouse já sobe o arquivo, antes de você enviar o formulário. A extensão só
fala com o painel na porta padrão (8765).

### Currículo (perfis por stack)

Edite em **Meu perfil → CVs → Editar**, com a prévia do PDF ao lado. Salvar grava o YAML do CV
(mantém os comentários e guarda a versão anterior em `config/<arquivo>.bak.yaml`) e refaz o PDF
com o mesmo nome. Cada idioma é um arquivo: a tela avisa quando um tem mais itens que o outro, mas
não traduz. Se preferir editar o YAML à mão, rode `cv pdf` depois.

```powershell
uv run night-shift cv check            # confere cada perfil e a versão em inglês
uv run night-shift cv pdf              # os 6 CVs fixos em output/cv/
```

Nome dos PDFs de CV: `cv_<nome>_<perfil><idioma><3 dígitos>.pdf`, com perfil 1 = python,
2 = ia, 3 = java e idioma 1 = português, 2 = inglês (ex.: `cv_fulano_silva_11456.pdf` é o
Python em português). Os 3 dígitos são sorteados uma vez e o nome se mantém; o recrutador só
vê o nome. **Não há CV por vaga:** cada vaga usa o CV fixo do seu tipo (perfil × idioma), então
`output/cv/` tem no máximo 6 arquivos.

```powershell
uv run night-shift rank --rescreen     # reclassifica a stack das vagas e refaz o filtro
```

Três perfis de CV, cada um com versão em inglês e sempre em **uma página**:

| Perfil | Arquivo | Níveis aceitos |
|---|---|---|
| Python backend | `config/cv_master.yaml` | júnior e pleno |
| IA / LLM | `config/cv_ia.yaml` | júnior e pleno |
| Java (foco em POO) | `config/cv_java.yaml` | só júnior |

Cada vaga é classificada numa stack pelo título (e, sem pista no título, pela descrição); a
nota, o CV e a carta usam o perfil dela. Níveis por stack em
`preferences.stack_levels` do `profile.yaml`. Vaga em inglês recebe CV e carta em inglês.

### Acompanhar uma rodada

No topo de todas as telas há **Buscar vagas**, que dispara uma busca na hora mesmo com a busca
automática desligada, e **Parar** enquanto ela roda. O **Motor** mostra etapa, vaga atual, notas
saindo, registro e histórico, e tem o **Desligar tudo**.

```powershell
uv run night-shift schedule disable    # desliga só a busca automática diária
uv run night-shift schedule enable     # religa
```

### Outreach (empresas sem vaga)

```powershell
uv run night-shift outreach -n 10     # acha contatos públicos e escreve as mensagens
uv run night-shift outreach --recheck -n 0   # só varre de novo os sites atrás de e-mail
```

As mensagens aparecem em **Mensagens**, no painel. Também são escritas em cada busca.

### Aplicar (assistido)

```powershell
uv run night-shift apply               # abre as vagas da fila automática já preenchidas
uv run night-shift apply --job 589     # uma vaga específica (Greenhouse/Lever/Ashby)
uv run night-shift apply --preview     # só preenche e tira print, sem enviar
```

O sistema preenche dados, CV do tipo da vaga e carta; **você confere, completa e clica em enviar**.

Perguntas que se repetem (pretensão, parentesco, inglês, senioridade...) ficam em **Meu perfil**:
você responde uma vez e o preenchimento usa, inclusive em listas de seleção. Para sites que
bloqueiam navegador automatizado (ex.: BTG), a **Mesa** lista as perguntas do formulário com as suas
respostas, prontas para copiar. CPF, dados de diversidade e saúde e aceite de
termos nunca são preenchidos nem guardados.
Ele nunca envia sozinho e nunca preenche CPF, raça, gênero, orientação ou deficiência.
Configure `application.current_company` e `application.answers` no `profile.yaml` e o
LinkedIn em `contact.linkedin` do `cv_master.yaml` para sobrar menos campo para você.

### Rodar sozinho toda noite

```powershell
uv run night-shift schedule install --at 00:30 --max-minutes 30   # janela 00:30–01:00
uv run night-shift schedule status               # "todo dia às 02:00"
uv run night-shift schedule run-now              # dispara agora, pelo mesmo caminho da noite
uv run night-shift off                           # desliga TUDO (pipeline, painel, tarefa)
uv run night-shift on                            # religa
uv run night-shift shortcuts                     # atalhos OFF / ON / Painel na área de trabalho
```

Cada execução grava um log em `logs/`. O PC precisa estar ligado (pode estar suspenso: a
tarefa acorda o PC) e com você logado.

## Desenvolvimento

```powershell
uv run pytest
uv run ruff check . ; uv run ruff format .
uv run alembic revision --autogenerate -m "descricao"   # após mudar models.py
```

## Stack

Python 3.13 · Typer · httpx · SQLAlchemy 2 · Alembic · Pydantic 2 · SQLite · Claude Code CLI · fpdf2 ·
FastAPI + React · Playwright · pywin32 (Job Object)
