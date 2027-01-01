# Criando uma policy local de jogo

Use este roteiro ao conectar um jogo novo ao GamePilot. O runtime chama `decide(observation, memory)` localmente, então o modelo ajuda a escrever e revisar a policy, mas não precisa decidir a cada frame.

## 1. Conecte apenas o necessário

- Implemente `observe() -> dict` no adapter com fatos estáveis: tela/fase, ator selecionado, vida, objetivo, ameaças visíveis e flags de progresso.
- Implemente `act(action)` para converter ações pequenas (`move_to`, `interact`, `attack`) aos comandos do jogo.
- Implemente `trace(observation)` opcional, retornando no máximo alguns campos estáveis. Não inclua coordenadas por frame nem o estado inteiro.
- Rode `gamepilot init pasta --name "Jogo" --mode plugin` e use `examples/plugin-demo.py` como contrato mínimo.

Para conferir um adapter completo antes de conectá-lo ao seu engine, execute `python -m gamepilot.cli play examples/grid-collect-game.py --log runs/grid-collect-game/policy.jsonl` e depois `summarize` esse log. O jogo de grade mostra observação, movimento, colisão, objetivo em etapas e trace compacto em um único arquivo.

## 2. Faça uma policy pequena

Uma policy recebe observação e memória, e devolve `action`, `summary`, `memory` e opcionalmente `done`. Codifique primeiro um objetivo curto observável, por exemplo: chegar a um item, interagir e confirmar que a flag de posse mudou. Só então acrescente ameaças, rotas alternativas e retries.

Guarde na memória somente decisões que precisam sobreviver entre quadros: alvo atual, etapa do objetivo, tentativas e último estado de saúde. Se a tela mudar para falha ou reinício, limpe a memória tática.

## 3. Itere com contexto compacto

```powershell
python -m gamepilot.cli play pasta/agent.py --log pasta/runs/tentativa.jsonl
python -m gamepilot.cli summarize pasta/runs/tentativa.jsonl --output pasta/runs/resumo.json
```

Para dividir uma execução longa em sessões, passe `--checkpoint pasta/runs/memoria.json` a `play`. O GamePilot salva a memória da policy localmente a cada decisão e a recupera na sessão seguinte. Reutilize o checkpoint ao continuar o mesmo estado do jogo; comece outro arquivo ao iniciar uma partida nova.

Ao pedir uma revisão a uma IA, envie apenas:

1. O contrato de `observation` e das ações do adapter.
2. A função `decide()` relevante.
3. O resumo do GamePilot e algumas linhas originais próximas da falha, se o resumo não explicar o caso.
4. O resultado desejado e uma condição concreta de sucesso.

Não envie todos os frames, imagens repetidas ou o JSONL inteiro de sondagens. O resumo substitui sequências repetidas e compacta listas de destinos, enquanto o log original fica local para investigação.

## Prompt inicial reutilizável

> Crie uma policy local para este jogo, usando somente os campos de observação e ações listados abaixo. Faça um objetivo observável por vez, guarde apenas memória tática necessária, trate morte/retry para não reaproveitar estado inválido, e retorne resumos curtos. Não invente campos do engine. Primeiro proponha uma policy mínima; depois revise-a usando apenas o resumo desta execução e as linhas do log citadas. Critério de sucesso: [descreva a flag ou tela que confirma a vitória].

Cole abaixo o contrato do adapter, o estado inicial e o critério de sucesso. Depois de cada tentativa, passe o resumo compacto do GamePilot.

`play` termina quando alcança `--max-seconds` ou `--max-steps`, o que vier primeiro. O teto padrão de decisões é 100.000; reduza com `--max-steps` se quiser limitar uma execução curta. Um checkpoint preserva a memória da policy, não o estado do jogo: mantenha a partida pausada entre processos ou confirme que o emulador não avançou.

