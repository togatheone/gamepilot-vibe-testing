# GamePilot

GamePilot es un runtime local para crear, ejecutar y depurar agentes pequeños y repetibles de prueba de juegos. Ofrece un modo visual basado en estados de pantalla y un modo plugin con un adaptador del juego y una policy Python. Una IA generativa puede ayudar a escribir o revisar la policy; la ejecución funciona localmente y no llama al modelo en cada frame.

**Idiomas:** [English](README.md) · [Português (Brasil)](README.pt-BR.md)

## Instalación

Requiere Python 3.11 o posterior.

```powershell
python -m pip install -e ".[desktop]"
```

## Flujo visual

Usa este modo para flujos sencillos de menús y pantallas con recortes pequeños como marcadores:

```powershell
gamepilot init mi-juego --name "Mi juego" --mode visual
gamepilot check mi-juego/agent.json
gamepilot run mi-juego/agent.json --assets mi-juego/assets --log mi-juego/runs/primera-ejecucion.jsonl
gamepilot summarize mi-juego/runs/primera-ejecucion.jsonl --output mi-juego/runs/resumen.json
```

Añade recortes de pantalla pequeños y distintos en `assets/`, y edita los estados, las acciones, los límites de tiempo y las condiciones de éxito o fallo. `gamepilot check` valida el plan antes de abrir el juego. `--dry-run` recorre el plan sin enviar entradas.

## Adaptador y policy del juego

Usa el modo plugin cuando el juego expone una API, telemetría, un socket de depuración o una interfaz de entrada:

```powershell
gamepilot init mi-agente --name "Mi juego" --mode plugin
```

Implementa `observe()`, `act(action)` y `decide(observation, memory)` en `mi-agente/agent.py`. Devuelve solo los datos necesarios para decidir, como la fase, la salud, el objetivo y las amenazas cercanas. La policy devuelve una acción, una memoria breve y un resumen conciso.

```powershell
gamepilot play mi-agente/agent.py --log mi-agente/runs/sesion.jsonl --max-seconds 600
gamepilot summarize mi-agente/runs/sesion.jsonl --output mi-agente/runs/resumen.json
```

El argumento opcional `--checkpoint` conserva la memoria de la policy entre sesiones. No pausa ni restaura el juego.

## Reducir el contexto de depuración

Al pedir ayuda a una IA, comparte el contrato del adaptador, el código relevante de la policy y un resumen compacto del fallo. Conserva localmente el JSONL completo. El resumidor agrupa acciones repetidas y reduce los datos grandes de consultas de rutas. El ahorro de tokens es una estimación de bytes divididos por cuatro, no un recuento real del tokenizador.

## Ejemplo de Commandos

`examples/commandos-mission0000-policy.py` usa `examples/commandos-sdmc-adapter.py` con un bridge opt-in de telemetría e input SDL. Una ejecución registrada completó el objetivo de radio de la misión 0000, detonó BARRIL1 y mantuvo vivo a COMANDO con 10 HP tras 1.806 pasos y 117 acciones. La policy y el adaptador son ejemplos y requieren el bridge del port nativo, que no está incluido aquí.

El adaptador también lee los estados `planting_bomb` y `extracting` de cada actor. Los traces compactos incluyen ARTIFIC, FRANCOT, CAMION y todos los objetivos de la misión con sus estados de finalización e interacción. Estas señales permiten crear policies para objetivos con explosivos y extracción; la policy de Commandos incluida todavía cubre solo la misión 0000.

`examples/commandos-mission0001-policy.py` es la primera policy experimental para la misión 0001. Usa waypoints authored para interceptar el CAMION, consulta rutas cercanas del navmesh para reducir la exposición a enemigos, transporta a ARTIFIC hasta DEPOSITO, coloca la bomba y planifica la extracción con entradas SDL normales. La suite local tiene 38 pruebas para las dos policies de la misión 0001 y el adaptador, y cubre transiciones, telemetría de vehículos, recuperación tras reinicio y detección de fallos fatales. `commandos-mission0001-boat-capture-probe.py` prueba por separado el rendezvous BALSA–CAMION usando el punto de desembarque y el waypoint a pie observados en el port. En las pruebas recientes en Ruzu, CONDUC cruzó el río, pero llegó después de que el camión pasara; las patrullas lo mataron. GamePilot todavía no ha completado la misión 0001.

El trace ahora registra el ángulo del CAMION, la posición mundial de entrada del asiento 0 y la distancia actual de CONDUC a ese asiento. En las pruebas Ruzu 008 y 009, la distancia aumentó mientras avanzaba el camión y la captura todavía falló. En la prueba 012, el probe siguió la posición dinámica del asiento, pero CONDUC llegó a esa fase con 10 HP y murió en la observación siguiente, a 492,9 unidades del asiento. La prueba 014 ejecutó el menú y el inicio de la misión dentro de una sola sesión de policy: los reintentos llegaron a la misión, pero CONDUC murió más tarde con 10 HP y el asiento del camión seguía a 754,2 unidades. Un diagnóstico nativo anterior que registró una captura asignaba rutas directamente dentro del harness del juego; no demuestra una captura con entradas normales del jugador ni con GamePilot. Según la prueba 014, el probe local ahora coloca a CONDUC en el waypoint anterior del camión (1474, 1449) y omite la orden lenta de regreso de BALSA. Es una hipótesis; la prueba en vivo está pendiente.

## Ejemplos incluidos

- `plugin-demo.py`: contrato mínimo de una policy local.
- `grid-collect-game.py`: juego pequeño autocontenido con llave y salida.
- `commandos-mission0000-policy.py` y `commandos-sdmc-adapter.py`: integración de referencia para un port específico.
- `commandos-mission0001-policy.py`: estrategia experimental, aún sin validar en una partida completa en el emulador.
- `commandos-mission0001-boat-capture-probe.py`: probe experimental para interceptar BALSA–CAMION; la prueba en vivo todavía falla.
- `template.json`: plan visual inicial.
- `authoring-checklist.pt-BR.md`: lista de comprobación para crear policies.

El ejemplo de cuadrícula termina en 13 pasos. Demuestra el contrato de policy en un juego autocontenido; no demuestra compatibilidad con otro juego externo.

## Límites

El adaptador visual usa comparación local de imágenes e input de escritorio. El modo plugin depende del adaptador y las interfaces específicas del juego. Commandos se validó con el bridge del port nativo; este paquete todavía no se ha validado con un segundo juego externo.

