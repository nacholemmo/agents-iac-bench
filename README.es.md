# agents-iac-bench

[English](README.md) · **Español**

¿Un equipo de subagentes de Claude Code escribe mejor Terraform que un agente solo?

Este repo pasa los mismos pedidos de infraestructura, escritos en lenguaje natural, por dos
configuraciones de Claude Code en modo headless (`claude -p`, autenticación por suscripción, sin
API key). El resultado se evalúa contra [Floci](https://floci.io), un emulador local de AWS en
`localhost:4566`. Nada toca nunca una cuenta real de AWS.

## Diseño

### Etapa 1 (actual): single vs multi

| Config | Qué recibe el agente |
|--------|----------------------|
| `single` | Claude Code solo. La herramienta `Agent` está deshabilitada, así que no puede lanzar subagentes. |
| `multi` | Claude Code como **coordinador** (`templates/multi/coordinator.md` se agrega al system prompt), más cuatro subagentes en `.claude/agents/`: **planner** (plan de recursos), **writer** (HCL), **reviewer** (seguridad y buenas prácticas; corre checkov y devuelve cambios) y **operator** (init/plan/apply; devuelve los errores al writer). |

Todo lo demás es idéntico entre las dos configuraciones:

- el mismo texto de `prompt.md`, enviado por stdin;
- el mismo modelo (`--model`, por defecto `claude-opus-5-5`) y el mismo esfuerzo (`--effort`,
  por defecto `medium`);
- el mismo `--max-turns` (por defecto 40);
- el mismo espacio de trabajo: `prompt.md`, el `provider.tf` base que apunta a Floci y un
  `CLAUDE.md` de workspace con las reglas de "Local cloud (floci)" (`templates/run_CLAUDE.md`);
- los mismos permisos de herramientas, con `--permission-mode dontAsk`, de modo que todo lo que
  no está en la lista permitida se rechaza. El agente puede leer y editar archivos en su propio
  directorio de trabajo y leer la skill de Floci. Puede correr `terraform *`, `checkov *`,
  `aws *` (el entorno está forzado a `test`/`test` y `localhost:4566`), los comandos de solo
  lectura `cat`, `tail` y `echo`, y los comandos de solo lectura de `floci` (`status`, `env`,
  `wait`, `services`, `version`). No puede detener ni reiniciar el emulador, correr Python ni
  usar la web. Los controles de rutas de Claude Code impiden que `cat`/`tail` lean fuera del
  directorio de trabajo (probado). Los archivos propios del benchmark (`tasks/`, `results/`,
  `templates/`, `bench/`) están denegados explícitamente. El `CLAUDE.md` del repo se excluye con
  `claudeMdExcludes`.
- el mismo entorno, incluida la skill de agente de Floci (ver más abajo). Los servidores MCP
  están apagados (`--strict-mcp-config`, y los conectores de claude.ai están deshabilitados).

### Etapa 2 (piloto): servidor MCP de Terraform encendido/apagado

`mcp/terraform-mcp.json` corre el servidor MCP de Terraform de HashiCorp con Docker
(`hashicorp/terraform-mcp-server:1.4.1`; hay que hacer pull antes). Sin un token de HCP
Terraform expone 9 herramientas de solo lectura para el registry público: documentación de
providers y módulos, últimas versiones y políticas. Nada de eso puede crear infraestructura.

`run.py --mcp on` le pasa el servidor a las dos configuraciones y permite sus herramientas:

- **Los subagentes también lo reciben.** Un subagente solo tiene las herramientas de su
  frontmatter, así que en `multi` la línea `tools:` de cada agente también recibe
  `mcp__terraform` en la etapa 2. Si no, solo podría usarlo el coordinador, que no escribe
  código.
- **La carga de herramientas es la de Claude Code por defecto.** Las herramientas MCP son
  *diferidas*: el agente ve sus nombres y tiene que cargarlas con ToolSearch antes de
  llamarlas. Así el servidor MCP sigue siendo la única diferencia con la etapa 1. Como
  consecuencia, puede que los agentes casi no lo llamen. En la prueba rápida de la tarea 10
  ninguna de las dos configuraciones lo hizo. Por eso `report.py --mcp on` muestra
  `mcp_calls_mean` y `mcp_used_rate`, contados a partir de las transcripciones del agente
  principal y de los subagentes. Las diferencias de la etapa 2 se leen junto con esas dos
  columnas.

Los resultados llevan la clave `mcp`, así que las filas de la etapa 1 y de la etapa 2 conviven
en el mismo CSV, y `runs/<config>-mcp/` mantiene separados sus directorios de trabajo.
`report.py --mcp on` escribe `results/summary_mcp-on.md` / `.png` y no toca el resumen de la
etapa 1.

### Dataset

15 pedidos en `tasks/NN-name/`. Cada uno tiene un `prompt.md` escrito como lo pediría una
persona, con nombres de recursos pero sin pistas de implementación, más un `verify.py` y un
`meta.json` con el nivel. **El agente nunca ve `verify.py`.** Cada `verify.py` usa boto3 contra
`localhost:4566` para probar el *comportamiento*, no el HCL. Por ejemplo, sube un archivo y
espera el registro en DynamoDB, o publica con un atributo de mensaje y comprueba qué cola lo
recibe.

| # | Nivel | Pedido | Qué comprueba `verify.py` |
|---|-------|--------|---------------------------|
| 01 | fácil | bucket S3 con versionado | sobrescribe un archivo y vuelve a leer la versión anterior |
| 02 | fácil | cola SQS + DLQ (maxReceiveCount 3) | un mensaje recibido 3 veces pasa a la DLQ |
| 03 | fácil | tabla DynamoDB con PK, SK y TTL | esquema de claves, TTL en `expires_at`, varias sesiones por usuario |
| 04 | fácil | topic SNS → suscripción SQS | un mensaje publicado llega a la cola |
| 05 | fácil | 3 parámetros SSM bajo una misma ruta | `GetParametersByPath` devuelve los 3 valores |
| 06 | media | subida a S3 notifica a SQS | subir un objeto produce un mensaje `ObjectCreated` |
| 07 | media | Lambda en Python escribe en DynamoDB | invocarla dos veces guarda 2 registros con ids únicos |
| 08 | media | SQS dispara una Lambda | enviar un trabajo produce `<job_id>.json` en S3 |
| 09 | media | secreto de Secrets Manager leído por una Lambda | la clave no está en variables de entorno; rotar el secreto cambia la salida de la Lambda |
| 10 | media | HTTP API de API Gateway → Lambda (JSON) | `GET /hello` devuelve 200 con el JSON `{"message": "hello"}` |
| 11 | difícil | S3 → SQS → Lambda → DynamoDB | subir un archivo crea un registro con el tamaño correcto; la cola tiene DLQ |
| 12 | difícil | fan-out SNS a 2 colas con filter policy | cada región llega solo a su cola |
| 13 | difícil | DynamoDB Stream → Lambda → SQS | un insert envía un mensaje y un update no |
| 14 | difícil | módulo reutilizable para dev y prod | nombres y tags en los dos entornos; el state muestra un módulo usado dos veces |
| 15 | difícil | IAM de mínimo privilegio para una Lambda | la Lambda lee `monthly/` y sus políticas solo permiten `s3:GetObject` sobre `monthly/*` más logs, sin comodines |

Antes de cerrar la lista, una prueba contra el Floci instalado (2.5.0) confirmó que funcionan
todos los servicios e integraciones que se usan acá. No hubo que reemplazar ninguna tarea. Cada
`verify.py` se comprobó contra una solución de referencia que se guarda fuera del repo: falla
con el emulador vacío y pasa con un despliegue correcto.

### Una corrida

Para cada tarea × config × repetición, `run.py`:

1. Reinicia Floci desde cero (`floci aws stop` + `floci aws start --detach` + `floci aws wait`)
   y verifica que el emulador esté vacío. Elimina los contenedores de Lambda que hayan quedado.
2. Crea `runs/<config>/<task>/<rep>/` solo con `prompt.md`, `provider.tf`, el `CLAUDE.md` de
   workspace y, para `multi`, `.claude/agents/`.
3. Corre ahí `claude -p --output-format json` con los flags de arriba. El comando exacto se
   guarda en `claude_cmd.json`, el resultado en `claude.json` y la transcripción de la sesión,
   incluidas las de los subagentes, en `transcript.jsonl` / `transcript/`.
4. La evalúa fuera del agente, registrando en `score.log`, en este orden:
   1. `terraform plan -detailed-exitcode`, que da `apply_ok` (el state no está vacío y el plan
      no da error) e `idempotent` (código de salida 0);
   2. `verify.py`, que da `verify_ok`;
   3. `checkov`, que da la cantidad de checks fallidos (`checkov_findings`) y de checks que el
      agente suprimió en el código con `#checkov:skip=...` (`checkov_skipped`);
   4. `terraform destroy`, que da `destroy_ok` (termina bien y deja el state vacío).
5. Agrega una fila a `results/results.csv`.

Las columnas del CSV son: `task, level, config, mcp, rep, verify_ok, apply_ok, idempotent,
checkov_findings, checkov_skipped, destroy_ok, turns, duration_s` (el `duration_ms` del propio
Claude, que excluye el tiempo en suspensión del host), `wall_s, input_tokens, output_tokens,
cache_creation_tokens, cache_read_tokens, cost_usd, stop_reason, model, session_id,
started_at, log_path`.

**Reanudable:** una corrida cuyo `(task, config, mcp, rep)` ya está en el CSV se saltea. Si
`claude` no devuelve resultado (por ejemplo, por el límite de uso de la suscripción), la
corrida **no** se registra y `run.py` se detiene. Para seguir, se vuelve a correr el mismo
comando más tarde.

## Cómo correrlo

Requisitos: Docker, el [CLI de floci](https://floci.io), Terraform ≥ 1.6, `uv`, checkov
(`uv tool install checkov`), Claude Code con sesión iniciada con una suscripción, y la skill de
Floci (`npx skills add floci-io/floci-cli -g -a claude-code`).

```sh
uv sync
floci aws start --detach && floci aws wait

uv run run.py --tasks 01 --configs single,multi --reps 1   # prueba rápida (2 corridas)
uv run run.py --dry-run                                     # lista las corridas pendientes
systemd-inhibit --what=sleep:idle uv run run.py --reps 2     # etapa 1 completa: 15 x 2 x 2 = 60 corridas (sin suspender)
uv run report.py                                            # results/summary.md + summary.png

docker pull hashicorp/terraform-mcp-server:1.4.1
systemd-inhibit --what=sleep:idle uv run run.py --mcp on --reps 2   # etapa 2: 60 corridas más
uv run report.py --mcp on                                  # results/summary_mcp-on.md + .png
```

Flags útiles: `--max-turns`, `--model`, `--effort`, `--timeout` (segundos por corrida de
claude), `--results PATH` (agrega a otro CSV, para pruebas rápidas), `--tasks 01,11` (ids o
nombres).

`report.py` arma una tabla por configuración y nivel con estas columnas: tasa de éxito
(verify), tasa de apply, tasa de idempotencia, tasa de destroy, hallazgos de checkov (mediana y
media de fallidos, media de suprimidos, media de fallidos + suprimidos), mediana de turnos,
mediana de duración y mediana de costo. También dibuja un gráfico de barras 2×2 con las
métricas principales.

## Seguridad

- `bench/safety.py` aborta la corrida si encuentra `AWS_PROFILE`, access keys que no sean
  `test`, session tokens, un `AWS_ENDPOINT_URL` que no sea local o `~/.aws/credentials`.
- Cada proceso hijo (claude, terraform, checkov, verify) recibe un entorno con esta
  configuración: credenciales `test`/`test`, `AWS_ENDPOINT_URL=http://localhost:4566`,
  `AWS_CONFIG_FILE` y `AWS_SHARED_CREDENTIALS_FILE` apuntando a `/dev/null`, y
  `ANTHROPIC_API_KEY` eliminada para que se use la suscripción.
- `provider.tf` tiene credenciales falsas y endpoints de localhost fijos para cada servicio que
  se usa.

## Entorno (fijo en todas las corridas, para ambas configuraciones)

| Componente | Versión |
|------------|---------|
| Claude Code | 2.1.330 (`claude -p` headless, autenticación por suscripción). La actualización automática está deshabilitada dentro de las corridas, la versión se guarda en cada fila (`claude_version`) y `run.py` se niega a mezclar versiones en un mismo archivo de resultados. |
| Terraform | 1.15.9, provider de AWS `~> 6.0` (6.73.0 al momento de armarlo) |
| Floci (emulador de AWS) | servidor 2.5.0 `floci-always-free`, imagen `floci/floci@sha256:a0fbf944…58e19`, CLI 1.0.0 |
| Skill de agente de Floci | **instalada** a nivel de usuario en `~/.claude/skills/floci`: skill `floci` de `floci-io/floci-cli` @ commit `2b721ae` (versión 1.0.6 en plugin.json). Presente para las dos configs en todas las corridas. |
| checkov | 3.4.6 |

## Resultados (etapa 1)

60 corridas (15 tareas × 2 configs × 2 repeticiones), todas con Claude Code 2.1.330, con
`claude-opus-5-5` y esfuerzo `medium`, con MCP apagado. Los datos crudos están en
`results/results.csv`, y las métricas recalculadas a partir de las transcripciones en
`results/results_enriched.csv`. La tabla completa está en `results/summary.md`.

![Resumen single vs multi](results/summary.png)

Las columnas de checkov son medias por corrida. *Fallidos* es lo que checkov informa como
fallido. *Suprimidos* cuenta los checks que el agente silenció en el código con
`#checkov:skip=...`.

| Nivel | Config | Éxito verificado | Idempotente | Checkov fallidos | Checkov suprimidos | Fallidos + suprimidos | Mediana de turnos (incl. subagentes) | Mediana de duración | Mediana de costo est. |
|-------|--------|---:|---:|---:|---:|---:|---:|---:|---:|
| fácil | single | 100% | 100% | 2.9 | 0 | 2.9 | 5 | 58 s | $0.14 |
| fácil | multi | 100% | 100% | 1.0 | 0.8 | 1.8 | 28 | 276 s | $0.77 |
| media | single | 100% | 100% | 9.6 | 0 | 9.6 | 9 | 108 s | $0.24 |
| media | multi | 100% | 90% | 6.9 | 1.9 | 8.8 | 35 | 369 s | $1.09 |
| difícil | single | 100% | 100% | 11.8 | 0 | 11.8 | 10 | 132 s | $0.29 |
| difícil | multi | 100% | 100% | 5.3 | 3.1 | 8.4 | 34 | 405 s | $1.18 |
| **todas** | **single** | **100%** | **100%** | **8.1** | **0** | **8.1** | **8** | **114 s** | **$0.22** |
| **todas** | **multi** | **100%** | **97%** | **4.4** | **1.9** | **6.3** | **32** | **367 s** | **$1.07** |

Qué muestran los números:

- **No hay diferencia en lo funcional.** Las dos configuraciones pasaron `verify.py` en sus 30
  corridas. Con este modelo, el dataset no separa a las dos configs por éxito.
- **El equipo entrega menos hallazgos de checkov, pero parte de la diferencia es supresión.**
  - **Solo checks fallidos:** multi tiene 4.4 por corrida contra 8.1 de single.
  - **Supresiones:** en 10 de sus 30 corridas, multi silenció 58 checks con `#checkov:skip`.
    Single nunca lo hizo.
  - **Fallidos + suprimidos:** la diferencia se achica a 6.3 contra 8.1.
  - **Ejemplos de supresión:** la tarea 13 pasa de 0 vs 10 (solo fallidos) a 9 vs 10, y la
    tarea 09 pasa de 5 vs 9 a 10 vs 9.
  - **Qué cubren las supresiones:** sobre todo endurecimiento de Lambda (X-Ray, firma de
    código, VPC, DLQ, concurrencia reservada, cifrado de variables de entorno), KMS y retención
    de logs de CloudWatch, y CMKs de DynamoDB. Cada una lleva una razón escrita, por ejemplo
    "X-Ray tracing not available in the local emulator" o "not required for this demo". La
    mayoría de esas razones son razonables para una demo local, pero la infraestructura no
    cambió.
- **Dónde el equipo arregla cosas de verdad.** Estos son checks que single falla y multi pasa
  sin suprimirlos:

  | Check (recursos fallidos, las 30 corridas) | Multi | Single |
  |-------|---:|---:|
  | Cifrado de SQS (CKV_AWS_27) | 0 | 25 |
  | Versionado de S3 | 0 | 12 |
  | Lifecycle de S3 | 1 | 14 |
  | Bloqueo de acceso público de S3 | 0 | 8 |
  | Point-in-time recovery de DynamoDB | 0 | 8 |
  | SecureString de SSM | 0 | 6 |

  En los checks de Lambda no arregla nada: los suprime o los deja fallando, igual que single.
  Las dos configs fallan siempre la replicación entre regiones de S3, KMS por defecto y el
  access logging, que para estos pedidos son ruido. Lo más probable es que la diferencia venga
  del subagente reviewer, que corre checkov y le devuelve arreglos, o supresiones, al writer.
- **El equipo cuesta mucho más.** Multi lleva unas 5× el costo estimado, 3× la duración y 4×
  los turnos.
- **Qué mide la comparación.** Single también tenía `checkov` permitido, pero nunca se le
  indicó que lo usara. Así que la comparación es "un equipo con un paso de revisión" contra
  "un agente solo sin instrucción de revisar", no los subagentes por sí solos. Un paso
  siguiente natural es una variante de `single` cuyo prompt le pida revisar con checkov antes
  de aplicar.
- **La única fila no idempotente es un artefacto de la evaluación.** En la tarea 09 (multi,
  rep 2), el agente hizo de la API key una variable obligatoria de Terraform sin valor por
  defecto, para que la clave nunca quede en un archivo. Después pasó la clave con `-var` al
  hacer apply. `verify.py` pasó. El harness después corre `plan` y `destroy` sin inputs, y los
  dos fallan con "No value for required variable", así que la fila tiene `apply_ok`,
  `idempotent` y `destroy_ok` en false. La fila se deja como está, porque las reglas fueron
  las mismas para las dos configs. Igual, muestra una decisión de diseño deliberada, no un
  despliegue roto.

## Resultados (piloto de la etapa 2)

Antes de gastar una matriz completa de 60 corridas, un piloto corrió `single` con `--mcp on`
en las tareas medias y difíciles, una repetición cada una (10 corridas). Las tareas 06–11 se
corrieron el 2026-11-22. El límite semanal de la suscripción frenó el piloto ahí. Las tareas
12–15 se corrieron el 2026-11-30, con el mismo Claude Code 2.1.330. Para entonces la
instalación global se había actualizado sola, así que se puso primero en el `PATH` una copia
aparte de la 2.1.330 (ver "Fijar la versión de Claude Code" más abajo). La tabla completa está
en `results/summary_mcp-on.md`.

| Tarea | Llamadas MCP | Verificada | Checkov fallidos (MCP on) | Checkov fallidos (etapa 1, rep 1) | Costo est. (MCP on) | Costo est. (etapa 1, rep 1) |
|------|---:|:---:|---:|---:|---:|---:|
| 06 | 0 | ✓ | 5 | 7 | $0.23 | $0.22 |
| 07 | 0 | ✓ | 10 | 10 | $0.28 | $0.24 |
| 08 | 0 | ✓ | 14 | 15 | $0.39 | $0.30 |
| 09 | 0 | ✓ | 8 | 8 | $0.29 | $0.21 |
| 10 | 0 | ✓ | 7 | 7 | $0.19 | $0.24 |
| 11 | 0 | ✓ | 18 | 16 | $0.42 | $0.33 |
| 12 | 0 | ✓ | 3 | 3 | $0.18 | $0.16 |
| 13 | 0 | ✓ | 9 | 11 | $0.31 | $0.42 |
| 14 | 0 | ✓ | 16 | 16 | $0.25 | $0.22 |
| 15 | 0 | ✓ | 14 | 14 | $0.33 | $0.39 |

- **El agente nunca llamó al servidor MCP.** No hizo ninguna llamada en las 10 corridas del
  piloto, ni en las 2 pruebas rápidas anteriores sobre la tarea 10 (una single y una multi).
  Las herramientas se cargan diferidas, así que el agente solo ve sus nombres. La única
  llamada a ToolSearch del piloto (tanda de tareas 06–11) cargó `Monitor`, no las herramientas
  MCP. Las tareas 12–15 no hicieron ninguna llamada a ToolSearch. Con la carga de
  herramientas por defecto de Claude Code, este modelo escribe Terraform para AWS sin
  consultar el registry.
- Todas las corridas pasaron `verify.py`, aplicaron, fueron idempotentes y se destruyeron
  limpiamente. Los hallazgos de checkov coinciden con la etapa 1 (mediana 8 vs 9 en media,
  14 vs 14 en difícil). La mediana de costo es $0.28 vs $0.24 en media y $0.31 vs $0.29 en
  difícil, dentro de la variación normal entre corridas.
- **Conclusión:** con la carga de herramientas por defecto, agregar el servidor MCP de
  Terraform no cambia nada medible, porque no se usa. Una etapa 2 completa volvería a medir
  básicamente la etapa 1. Para medir lo que aporta el MCP *cuando se usa*, hay que cargar las
  herramientas de entrada (`ENABLE_TOOL_SEARCH=false`). Y entonces hay que volver a correr
  también la etapa 1 de la misma forma, para que el servidor MCP siga siendo la única
  diferencia entre las etapas.

### Fijar la versión de Claude Code

`run.py` se niega a agregar filas de una versión de Claude Code distinta de la que ya está en
`results.csv`. Si la instalación global se actualizó sola, se instala la versión fijada en una
carpeta aparte y se la pone primera en el `PATH` solo para la corrida:

```
npm install --prefix /path/to/cc-2.1.330 --no-save @anthropic-ai/claude-code@2.1.330
PATH="/path/to/cc-2.1.330/node_modules/.bin:$PATH" DISABLE_AUTOUPDATER=1 uv run run.py ...
```

## Limitaciones

- **Un emulador no es AWS.** Floci no aplica políticas de IAM, cuotas de recursos ni la
  mayoría de los límites de los servicios, y no verifica firmas. Una corrida que pasa acá
  puede fallar igual en AWS real, por ejemplo por un permiso faltante o una colisión de
  nombres. Por eso la tarea 15 inspecciona las políticas de IAM de forma estática.
- **Límite de turnos y resumen JSON en `multi`.** Los subagentes corren en segundo plano, y
  cada notificación de un subagente vuelve a despertar al coordinador. Por eso el JSON final
  de `claude -p` informa `num_turns`, `duration_ms` y `usage` solo del *último tramo* de la
  sesión. `total_cost_usd` y `modelUsage` son acumulados. `bench/metrics.py` recalcula las
  métricas a partir de las transcripciones guardadas:
  - `turns` son los turnos de API de la sesión principal;
  - `turns_total` suma los turnos de los subagentes;
  - `duration_s` va del primer al último evento de la transcripción;
  - los tokens salen de `modelUsage`.

  `report.py` aplica esto a todas las filas y escribe `results/results_enriched.csv`. Por el
  mismo motivo, `--max-turns` limita cada tramo del coordinador, no la sesión `multi` entera
  ni a los subagentes. Hay que comparar `turns_total`, costo y duración, no solo `turns`.
- **El costo es una estimación.** `total_cost_usd` lo calcula Claude Code a partir del uso de
  tokens con precios de la API. Con una suscripción no se cobra ese monto.
- **Contexto compartido a nivel de usuario.** El `CLAUDE.md`, las skills y los plugins de
  usuario se cargan en las dos configuraciones. Son idénticos para ambas, pero forman parte
  del entorno. Los `CLAUDE.md` de proyecto del repo se excluyen.
- **Muestras chicas.** 15 tareas × pocas repeticiones dan intervalos de confianza amplios. Las
  corridas de un LLM no son deterministas, así que conviene usar al menos 2 repeticiones.
- **La evaluación supone una raíz que corre sin inputs.** El `plan` y el `destroy` posteriores
  a la corrida no pasan valores `-var`. Una configuración que necesita inputs al hacer plan se
  evalúa como no aplicada, no idempotente y no destruida, aunque funcione. La tarea 09 tiene
  una fila así.
- `checkov` cuenta checks fallidos. Algunos, como las CMKs de KMS o la replicación entre
  regiones, son discutibles para estos pedidos. Hay que leerlos en términos relativos, no
  absolutos.
