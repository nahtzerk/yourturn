<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="art/logo.svg">
    <img alt="yourturn" src="art/logo-light.svg" width="340">
  </picture>
</p>

<p align="center"><a href="README.md">English</a> · <b>Português</b></p>

<p align="center">Um plugin do Claude Code para quem roda várias sessões ao mesmo tempo: um board que mostra qual sessão precisa de você, qual está esperando a sua vez e do que cada uma trata.</p>

---

Com cinco sessões do Claude Code rodando em paralelo, o trabalho deixa de ser o código e vira
ir de terminal em terminal descobrir quem travou num pedido de permissão, quem terminou há dez
minutos e quem ainda está trabalhando. O yourturn registra cada sessão por hooks e coloca todas
num board Kanban, com um resumo de três linhas de cada uma, para você ir direto na que precisa
de você.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="art/board-dark.png">
    <img alt="O board: precisa de você, sua vez, trabalhando, ociosas" src="art/board-light.png" width="900">
  </picture>
</p>

<p align="center"><sub>Dados de demonstração. O board no navegador; dentro do Herdr é uma aba com as mesmas colunas.</sub></p>

## O que faz

- **Todas as sessões num board**, em quatro colunas: 🔴 precisa de você (pedido de permissão
  ou pergunta), 🟡 sua vez (terminou um turno), 🟢 trabalhando, ⚪ ociosa. Cada card mostra o
  projeto, a branch, há quanto tempo está naquele estado, a ferramenta em uso e um resumo:
  *goal / done / now* (o board está em inglês; o resumo sai no idioma em que você conversa).
- **Nomes que distinguem as sessões:** cada card traz o nome que as outras sessões usam para
  mandar mensagem a ela (`api-3f`), ou o nome da aba no Herdr.
- **Notificações no macOS** quando uma sessão precisa de você, ou termina um turno de mais de um
  minuto. Com o `terminal-notifier` (`brew install terminal-notifier`), o clique leva ao
  terminal no Herdr.
- **Dentro do [Herdr](https://github.com/herdrdev/herdr)**: o board como uma aba, aberta pela
  barra lateral ou com ⌘⇧S (Ctrl+Shift+S fora do Mac). Clicar num card foca o terminal do
  agente, ou reabre uma sessão fechada com `claude --resume`.
- **Teclado** (Herdr): `j`/`k` movem, `↵` abre, `n` abre a sessão que espera há mais tempo,
  `d` dispensa, `o` mostra os detalhes.
- **Sem ruído:** a coluna "sua vez" é a fila de trabalho e ganha o dobro da largura; colunas
  vazias encolhem; trocas repetidas da mesma sessão viram uma linha no feed; sessões paradas há
  mais de um dia ficam atrás de uma linha "+N".
- **Sem Herdr**: `~/.claude/yourturn/index.html` abre em qualquer navegador.

## Começando

No Claude Code:

```
/plugin marketplace add nahtzerk/yourturn
/plugin install yourturn@yourturn
```

Os hooks começam a registrar na próxima sessão. Se o Herdr estiver instalado, a primeira sessão
também o configura sozinha: instala o mod, o mantém em dia a cada atualização do plugin e cria o
atalho quando a tecla está livre. Nunca edita um layout sozinha: a primeira sessão também pergunta se você quer a entrada "Sessions" na barra
lateral do layout; para fazer depois, peça ao Claude **"configure o yourturn no Herdr"** (`/yourturn:yourturn-setup-herdr`).
Para desligar a parte automática: `touch ~/.claude/yourturn/herdr-auto-off`.

Requisitos: Python 3 (só a biblioteca padrão). Herdr e `terminal-notifier` são opcionais.

## Custo e privacidade

- Depois de cada turno, uma chamada `claude -p --model haiku` em segundo plano lê os últimos
  ~14 mil caracteres do transcript da sessão e escreve o resumo de três linhas. Isso conta no seu
  uso do Claude (uma chamada pequena de Haiku por turno que aumentou o transcript em 1,5 KB ou
  mais). Para desligar: `touch ~/.claude/yourturn/summaries-off` ou `YOURTURN_SUMMARIES=off`.
- Tudo fica na sua máquina, em `~/.claude/yourturn/` (`sessions/*.json`, `feed.json`,
  `state.json`, `index.html`). Nada sai dela além dessa chamada de resumo.
- Desligar notificações: `touch ~/.claude/yourturn/notify-off`.
- Outra pasta: defina `YOURTURN_HOME`.

## Estrutura

| Caminho | O quê |
|---|---|
| `hooks/` | `hooks.json` liga SessionStart, UserPromptSubmit, PostToolUse, PermissionRequest, Notification, Stop, SessionEnd e PreCompact ao `yourturn.py`. Nunca trava uma sessão: qualquer erro sai com 0 e vai para `errors.log`. |
| `herdr/mods/yourturn/` | O mod do Herdr. Lê o `state.json` com `watchFolder`, junta o status dos agentes do próprio Herdr e usa `agent.focus`, `tab.new`, `tab.select`, `space.select`, `pane.focus`. |
| `scripts/install_herdr.py` | Instala o mod (`mod`), o atalho (`keys`), os dois sozinhos se o Herdr existir (`auto`) e a entrada na barra lateral (`nav <layout>`). Não sobrescreve nada que não tenha instalado. |
| `skills/yourturn-setup-herdr/` | A skill que conduz a configuração no Herdr. |
| `tests/` | `python3 -m unittest discover -s tests`: eventos de hook simulados e execuções do instalador numa pasta temporária. |

## Limites

- Feito e usado no macOS. Linux e Windows não foram testados: os hooks e o instalador são
  Python puro com caminhos neutros, e as notificações são puladas fora do macOS.
- A entrada na barra lateral fica numa cópia pessoal do seu layout do Herdr, que não acompanha
  as atualizações do original. O atalho funciona em qualquer layout.

## Licença

[Apache 2.0](LICENSE).
