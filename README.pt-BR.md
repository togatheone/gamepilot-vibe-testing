# GamePilot

GamePilot é uma ferramenta local para criar, rodar e depurar agentes pequenos de teste de jogos. Ela oferece um modo visual com planos de estados e um modo plugin com um adapter do jogo e uma policy Python. O modelo de IA pode ajudar a escrever e revisar a policy; a execução roda localmente, sem chamada ao modelo por quadro.

## Instalação

Requer Python 3.11 ou superior.

```powershell
python -m pip install -e ".[desktop]"
```

## Fluxo visual

Use este modo para fluxos simples de menus e telas, com marcadores de imagem:

```powershell
gamepilot init meu-jogo --name "Meu jogo" --mode visual
gamepilot check meu-jogo/agent.json
gamepilot run meu-jogo/agent.json --assets meu-jogo/assets --log meu-jogo/runs/partida.jsonl
gamepilot summarize meu-jogo/runs/partida.jsonl --output meu-jogo/runs/resumo.json
```

Adicione pequenos recortes de tela em `assets/` e edite os estados, ações, timeouts e condições de vitória/derrota. `gamepilot check` valida o plano antes de abrir o jogo. `--dry-run` percorre o plano sem enviar ações.

## Fluxo com adapter do jogo

Use um adapter quando o jogo expõe API, telemetria, socket de depuração ou comandos de input:

```powershell
gamepilot init meu-agente --name "Meu jogo" --mode plugin
```

Implemente `observe()`, `act(action)` e `decide(observation, memory)` em `meu-agente/agent.py`. Retorne apenas os fatos necessários à decisão, como fase, vida, objetivo e ameaças. A policy retorna a ação, a memória curta e um resumo conciso. Veja [`examples/plugin-demo.py`](examples/plugin-demo.py) e o [passo a passo](examples/authoring-checklist.pt-BR.md).

```powershell
gamepilot play meu-agente/agent.py --log meu-agente/runs/partida.jsonl --max-seconds 600
gamepilot summarize meu-agente/runs/partida.jsonl --output meu-agente/runs/resumo.json
```

O checkpoint opcional (`--checkpoint`) conserva a memória da policy entre sessões; ele não pausa nem restaura o estado do jogo.

## Iterar gastando menos contexto

Quando pedir ajuda a uma IA, envie o contrato do adapter, a parte relevante da policy e o resumo compacto da falha. Mantenha o log integral local para investigação. O resumo agrupa ações repetidas e reduz sondagens de rota extensas. A redução de tokens é uma estimativa por bytes ÷ 4, não uma contagem por tokenizer.

Na execução bem-sucedida de Commandos incluída como exemplo, o resumo compactou um log de 4,0 MB para 97,9 KB, estimando 97,6% menos tokens. O jogo de grade local concluiu em 13 passos. São demonstrações do contrato e do resumidor; o exemplo de grade é sintético.

## Exemplo de Commandos

[`examples/commandos-mission0000-policy.py`](examples/commandos-mission0000-policy.py) usa o adapter [`examples/commandos-sdmc-adapter.py`](examples/commandos-sdmc-adapter.py) com uma ponte opt-in de telemetria/input SDL. A policy concluiu a missão 0000: rádio completado, barril detonado e COMANDO vivo com 10 HP, em 1.806 passos e 117 ações. O código-fonte do jogo e a ponte nativa não fazem parte deste repositório; adapte o adapter às interfaces do seu próprio jogo.

O adapter também lê os estados `planting_bomb` e `extracting` de cada ator. Os traces compactos incluem ARTIFIC, FRANCOT, CAMION e todos os objetivos da missão, com estados de conclusão e interação. Esses sinais dão suporte a policies para objetivos com explosivos e extração; a policy de referência do Commandos ainda cobre somente a missão 0000.

`examples/commandos-mission0001-policy.py` é uma policy experimental do GamePilot para a missão 0001. Ela planeja o transporte por balsa, a captura do CAMION, o objetivo explosivo e a extração. A suíte local passa em 54 testes. As execuções 044–047 melhoraram as rotas da balsa e recuperaram deslocamentos travados. A 048 testou fogo defensivo; a 049 testou foco persistente no atacante, mas CONDUC morreu no passo 156 antes de capturar o caminhão. A policy agora prioriza ameaças ativas com metralhadora; a suíte de 55 testes passou, mas esse ajuste ainda precisa de validação ao vivo. DEPOSITO, a missão completa e o hardware Switch continuam sem validação. Veja o [relatório do run 049](docs/commandos-mission0001-gamepilot-run-049.md), o [relatório do run 048](docs/commandos-mission0001-gamepilot-run-048.md) e o [histórico dos runs 044–047](docs/commandos-mission0001-gamepilot-runs-044-047.md).

## Exemplos incluídos

- `plugin-demo.py`: contrato mínimo de policy local.
- `grid-collect-game.py`: jogo pequeno autocontido com chave e saída.
- `commandos-mission0000-policy.py` e `commandos-sdmc-adapter.py`: integração de referência.
- `commandos-mission0001-policy.py`: experimental mission strategy; live truck capture and bomb planting are verified separately, while full-mission completion remains unverified.
- `template.json`: plano visual inicial.
- `authoring-checklist.pt-BR.md`: guia de autoria e prompt inicial reutilizável.

## Limites

O adapter visual usa correspondência local de imagens e input de desktop; o modo plugin depende das interfaces implementadas para cada engine. A integração de Commandos foi validada, mas o projeto ainda não foi integrado a um segundo jogo externo real. Não há arquivo de licença neste primeiro envio.

