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

`examples/commandos-mission0001-policy.py` é a primeira policy experimental para a missão 0001. Ela usa waypoints authored para interceptar o CAMION, consulta rotas próximas no navmesh para reduzir exposição a hostis, transporta ARTIFIC até DEPOSITO, planta a bomba e planeja a extração com comandos SDL normais. A suíte local tem 38 testes para as duas policies da missão 0001 e o adapter, cobrindo transições, telemetria de veículo, retomada após reinício e detecção de falha fatal. O probe `commandos-mission0001-boat-capture-probe.py` testa separadamente o rendezvous BALSA–CAMION usando a posição de desembarque e o waypoint a pé já observados no port. Nos testes ao vivo recentes no Ruzu, CONDUC atravessou o rio, mas chegou depois que o caminhão passou; patrulhas o mataram. A missão 0001 ainda não foi concluída pelo GamePilot.

O trace agora registra o ângulo do CAMION, a posição mundial de entrada do assento 0 e a distância atual do CONDUC até esse assento. Nas rodadas Ruzu 008 e 009, a distância aumentou enquanto o caminhão avançava, e a captura ainda falhou. Na rodada 012, o probe perseguiu a posição dinâmica do assento, mas CONDUC chegou à perseguição com 10 HP e morreu na observação seguinte, a 492,9 unidades do assento. A rodada 014 testou menu e início da missão na mesma sessão da policy: a lógica de repetição chegou à missão, mas CONDUC morreu depois com 10 HP, ainda a 754,2 unidades do assento do caminhão. Um diagnóstico nativo anterior que registrou captura atribuía rotas diretamente dentro do harness do jogo; isso não comprova captura por comandos normais do jogador ou pelo GamePilot. Com base na rodada 014, o probe local agora posiciona CONDUC no waypoint anterior do caminhão (1474, 1449) e pula a ordem lenta de retorno da BALSA. É uma hipótese; o reteste ao vivo ainda está pendente.

## Exemplos incluídos

- `plugin-demo.py`: contrato mínimo de policy local.
- `grid-collect-game.py`: jogo pequeno autocontido com chave e saída.
- `commandos-mission0000-policy.py` e `commandos-sdmc-adapter.py`: integração de referência.
- `commandos-mission0001-policy.py`: estratégia experimental, ainda sem validação completa no emulador.
- `commandos-mission0001-boat-capture-probe.py`: probe experimental de interceptação BALSA–CAMION; o teste ao vivo ainda falha.
- `template.json`: plano visual inicial.
- `authoring-checklist.pt-BR.md`: guia de autoria e prompt inicial reutilizável.

## Limites

O adapter visual usa correspondência local de imagens e input de desktop; o modo plugin depende das interfaces implementadas para cada engine. A integração de Commandos foi validada, mas o projeto ainda não foi integrado a um segundo jogo externo real. Não há arquivo de licença neste primeiro envio.

