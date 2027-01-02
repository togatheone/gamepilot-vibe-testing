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

`examples/commandos-mission0001-policy.py` es la primera policy experimental para la misión 0001. Usa waypoints authored para interceptar el CAMION, consulta rutas cercanas del navmesh para reducir la exposición a enemigos, transporta a ARTIFIC hasta DEPOSITO, coloca la bomba y planifica la extracción con entradas SDL normales. Veinticuatro pruebas unitarias cubren transiciones principales, incluida la telemetría duplicada de vehículos, la recuperación tras reinicio, la espera a que termine el movimiento y la detección de fallos fatales. En ejecuciones reales en Ruzu, CONDUC cruzó el río, pero el navmesh no encontró una ruta alcanzable hasta el camión desde el punto de desembarque y las patrullas lo mataron. La policy ahora termina con fallo cuando muere un personaje necesario; la misión completa aún no se ha validado.

## Ejemplos incluidos

- `plugin-demo.py`: contrato mínimo de una policy local.
- `grid-collect-game.py`: juego pequeño autocontenido con llave y salida.
- `commandos-mission0000-policy.py` y `commandos-sdmc-adapter.py`: integración de referencia para un port específico.
- `commandos-mission0001-policy.py`: estrategia experimental, aún sin validar en una partida completa en el emulador.
- `template.json`: plan visual inicial.
- `authoring-checklist.pt-BR.md`: lista de comprobación para crear policies.

El ejemplo de cuadrícula termina en 13 pasos. Demuestra el contrato de policy en un juego autocontenido; no demuestra compatibilidad con otro juego externo.

## Límites

El adaptador visual usa comparación local de imágenes e input de escritorio. El modo plugin depende del adaptador y las interfaces específicas del juego. Commandos se validó con el bridge del port nativo; este paquete todavía no se ha validado con un segundo juego externo.

## Actualización: ejecución 054 de Commandos, misión 0001

La ejecución 054 llegó al punto de encuentro del ferry, pero el piloto se atascó antes de que CONDUC desembarcara y no completó la misión. Encontramos dos causas: las órdenes defensivas podían adelantarse mientras CONDUC estaba a bordo de BALSA, y la telemetría podía seleccionar una entrada duplicada de BALSA en `(0, 0)`. La policy ahora omite esas órdenes durante el trayecto y el adaptador selecciona la BALSA más cercana a LANCHERO. Añadimos una prueba de regresión para el registro duplicado. Pasan las 61 pruebas; estos cambios aún necesitan una nueva ejecución en vivo en Ruzu. Consulta [el informe de la ejecución 054](docs/commandos-mission0001-gamepilot-run-054-followup.md).


## Validación en vivo más reciente (2027-01-02)

La policy de la misión 0001 ahora se reanuda a partir de la telemetría del conductor y mantiene la conducción del camión por delante del combate mientras CONDUC está en CAMION. La suite pasa **65 pruebas**. La ejecución en vivo 057 llegó a `BALSA returning for ARTIFIC` tras 349 decisiones y 12 acciones, pero alcanzó el límite de 45 segundos. La misión aún no está completada. Detalles: [ejecuciones 055–057](docs/commandos-mission0001-gamepilot-runs-055-058.md).

## Validación en vivo más reciente (2027-01-02)

La policy de la misión 0001 se reanuda desde la telemetría del conductor y mantiene la conducción del camión por delante del combate mientras CONDUC está en CAMION. La suite pasa **66 pruebas**. La ejecución 058 colocó la carga en DEPOSITO y llevó a ARTIFIC de vuelta en la balsa, pero el runtime terminó con `complete` y `failed` activos después de la muerte de los comandos: fue un fallo, no una victoria. La policy ahora prioriza `failed`. Detalles: [ejecuciones 055–058](docs/commandos-mission0001-gamepilot-runs-055-058.md).


## Validación en vivo más reciente (2027-01-02)

La policy pasa **66 pruebas**, pero la misión 0001 aún no está completada. Una ejecución limpia capturó CAMION; luego la telemetría mostró a CONDUC fuera del vehículo y el camión detenido tras la primera orden de conducción. El fuego enemigo terminó la prueba. La policy también prioriza el indicador nativo `failed` cuando aparece junto con `complete`. Detalles: [ejecuciones 055–059](docs/commandos-mission0001-gamepilot-runs-055-059.md).

## Validación más reciente: ejecuciones 096–097 (2027-01-02)

En la ejecución 096, GamePilot completó el objetivo DEPOSITO y extrajo a COMANDO, FRANCOT y ARTIFIC, pero LANCHERO y CONDUC murieron y CAMION fue destruido. Los indicadores nativos del resultado quedaron inactivos, así que el agente seguía atascado en el aviso de salida. La policy ahora clasifica ese estado como fallo, sin declarar una victoria ni quedarse en un bucle. La ejecución 097 confirmó el estado final guardado en una decisión. El módulo de pruebas de la misión pasa **64 pruebas**. La misión 0001 aún necesita una victoria completa con los comandos requeridos vivos. Consulta [las ejecuciones 096–097](docs/commandos-mission0001-gamepilot-runs-096-097.md).

## Validación en vivo más reciente: ejecuciones 107–124 (2027-01-02)

La policy mantiene CAMION en el tramo interior hasta completar DEPOSITO y usa rutas del navmesh para retirar a CONDUC cuando tiene poca vida. La suite actual pasa **72 pruebas**. Las ejecuciones en Ruzu con el código fuente actual llegaron al trayecto entre la balsa y el camión, pero el fuego de las patrullas mató a CONDUC; en la ejecución 124 también se perdió CAMION antes de capturarlo. La misión 0001 sigue sin completarse; aún hay que cambiar el acercamiento y el punto de desembarque. Consulta [las ejecuciones 107–124](docs/commandos-mission0001-gamepilot-runs-107-124.md).

## Validación en vivo más reciente: ejecuciones 125–128 (2027-01-02)

La suite de GamePilot pasa **84 pruebas**. Las órdenes rápidas del ferry permitieron que CONDUC capturara CAMION; en la ejecución 128 se completó el objetivo DEPOSITO y CAMION junto con CONDUC llegaron a la extracción. ARTIFIC murió por el fuego de las patrullas tras bajar de BALSA, por lo que la misión 0001 sigue sin completarse. La nueva lógica para extraer a los pasajeros del ferry aún necesita una ejecución limpia en vivo. Consulta [las ejecuciones 125–128](docs/commandos-mission0001-gamepilot-runs-125-128.md).

