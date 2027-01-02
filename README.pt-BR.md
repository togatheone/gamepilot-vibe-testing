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

`examples/commandos-mission0001-policy.py` é a primeira policy experimental para a missão 0001. Ela usa waypoints authored para interceptar o CAMION, consulta rotas próximas no navmesh para reduzir exposição a hostis, transporta ARTIFIC até DEPOSITO, planta a bomba e planeja a extração com comandos SDL normais. Vinte e quatro testes unitários cobrem transições principais, incluindo telemetria duplicada de veículo, retomada após reinício, espera pelo fim do movimento e detecção de falha fatal. Em execuções reais no Ruzu, o CONDUC atravessou o rio, mas o navmesh não encontrou rota alcançável até o caminhão a partir do desembarque e as patrulhas o mataram. A policy agora encerra com falha quando um personagem necessário morre; a conclusão completa da missão ainda não foi validada.

## Exemplos incluídos

- `plugin-demo.py`: contrato mínimo de policy local.
- `grid-collect-game.py`: jogo pequeno autocontido com chave e saída.
- `commandos-mission0000-policy.py` e `commandos-sdmc-adapter.py`: integração de referência.
- `commandos-mission0001-policy.py`: estratégia experimental, ainda sem validação completa no emulador.
- `template.json`: plano visual inicial.
- `authoring-checklist.pt-BR.md`: guia de autoria e prompt inicial reutilizável.

## Limites

O adapter visual usa correspondência local de imagens e input de desktop; o modo plugin depende das interfaces implementadas para cada engine. A integração de Commandos foi validada, mas o projeto ainda não foi integrado a um segundo jogo externo real. Não há arquivo de licença neste primeiro envio.

## Atualização: execução 054 do Commandos, missão 0001

A execução 054 chegou ao rendezvous da balsa, mas o piloto travou antes de o CONDUC desembarcar e não concluiu a missão. Encontramos duas causas: ações defensivas podiam assumir a prioridade enquanto CONDUC estava na BALSA, e a telemetria podia selecionar um registro duplicado da BALSA em `(0, 0)`. A policy agora suspende essas ações durante a travessia, e o adapter escolhe a BALSA mais próxima do LANCHERO. Adicionamos um teste de regressão para o registro duplicado. Os 61 testes passam; essas mudanças ainda precisam de uma nova rodada ao vivo no Ruzu. Veja [o relatório da execução 054](docs/commandos-mission0001-gamepilot-run-054-followup.md).


## Validação ao vivo mais recente (2027-01-02)

A policy da missão 0001 agora retoma pelo estado real do motorista e mantém a direção do caminhão à frente do combate enquanto CONDUC está no CAMION. A suíte passa em **65 testes**. A rodada ao vivo 057 chegou a `BALSA returning for ARTIFIC` após 349 decisões e 12 ações, mas atingiu o limite de 45 segundos. A missão ainda não foi concluída. Detalhes: [rodadas 055–057](docs/commandos-mission0001-gamepilot-runs-055-058.md).

## Validação ao vivo mais recente (2027-01-02)

A policy da missão 0001 retoma pelo estado real do motorista e mantém a direção do caminhão à frente do combate enquanto CONDUC está no CAMION. A suíte passa em **66 testes**. A rodada 058 plantou a carga no DEPOSITO e levou ARTIFIC de volta na balsa, mas o runtime terminou com `complete` e `failed` ativos após a morte dos comandos: foi uma falha, não uma vitória. A policy agora dá prioridade a `failed`. Detalhes: [rodadas 055–058](docs/commandos-mission0001-gamepilot-runs-055-058.md).


## Validação ao vivo mais recente (2027-01-02)

A policy passa em **66 testes**, mas a missão 0001 ainda não foi concluída. Uma rodada limpa capturou CAMION; em seguida, a telemetria mostrou CONDUC fora do veículo e o caminhão parado após a primeira ordem de direção. O fogo inimigo encerrou o teste. A policy também passou a tratar o sinal nativo `failed` como prioritário quando aparece junto a `complete`. Detalhes: [rodadas 055–059](docs/commandos-mission0001-gamepilot-runs-055-059.md).



### Validação ao vivo mais recente da missão 0001

A policy e a suíte de regressão agora têm 68 testes unitários aprovados. Na execução 064 no Ruzu, rastejar antes do primeiro deslocamento exposto permitiu que CONDUC chegasse ao CAMION e embarcasse; o caminhão iniciou a rota de extração. A execução ainda falhou: CONDUC e CAMION foram destruídos antes de concluir a extração. A missão 0001 ainda não foi aprovada. Consulte o [relatório das execuções 060–064](docs/commandos-mission0001-gamepilot-runs-060-064.md).


## Atualização mais recente do GamePilot na missão 0001 (2027-01-02)

A suíte local completa passou em **73 testes**. A execução 074 ainda falhou após 338 decisões: CONDUC recebeu dano pesado entre o comando para rastejar e a confirmação da postura pela telemetria. A política agora aguarda a confirmação antes de emitir rotas ou ações de bomba, inclusive durante o intervalo para repetir o comando. Essa mudança ainda não foi validada em uma nova execução ao vivo no Ruzu; a conclusão da missão continua sem confirmação. Veja [o relatório da execução 074](docs/commandos-mission0001-gamepilot-run-074-and-crawl-ack.md).

## Atualização do Commandos, missão 0001 (2027-01-02)

A policy experimental do GamePilot agora envia o CAMION primeiro ao waypoint interno `(960, 800)`, usado pelo diagnóstico nativo de rota. A suíte local completa passa em **76 testes**. A execução ao vivo 082 não validou a rota: a ponte excedeu o tempo aguardando confirmação do comando 4 durante a inicialização do menu. A conclusão da missão continua sem validação. [Detalhes da execução 082](docs/commandos-mission0001-gamepilot-run-082-safe-truck-route-point.md).

## Teste ao vivo do Commandos — execução 083

A execução 083 entrou na missão 0001, mas falhou durante a interceptação do CAMION em movimento: o fogo inimigo reduziu o caminhão a 30 HP antes de CONDUC embarcar. O novo waypoint de direção `(960, 800)` ainda não foi alcançado nem validado. A suíte de 76 testes passa. [Relatório da execução 083](docs/commandos-mission0001-gamepilot-run-083-live-intercept-failure.md).


## Teste ao vivo do Commandos — execução 088

A suíte da policy passa em **82 testes**. A execução 088 falhou antes do objetivo: o fogo inimigo matou CONDUC enquanto ele se aproximava do CAMION, e DEPOSITO não foi concluído. Portanto, a nova lógica de saída com o COMANDO a pé ainda não foi testada ao vivo. [Relatório da execução 088](docs/commandos-mission0001-gamepilot-run-088-foot-exit-attempt.md).
