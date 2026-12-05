# SUITE-CHANGELOG — versionado de la suite Kuraka

Registro de versiones del framework (agentes + skills + rules + commands + scripts).
La versión vigente vive en `SUITE-VERSION` (una línea). Cada `mount` la estampa en
`.claude/.kuraka-mount-manifest.json` (`suite_version`) del proyecto consumidor, y
`kuraka-backup.py` la copia al `meta.yaml` de cada ciclo archivado — así cada RETRO
queda atribuido a la versión de suite con la que corrió, y se puede comparar
retrabajo/ajustes entre versiones.

## Esquema de versión (semver adaptado)

- **MAJOR** — cambio que rompe contrato con proyectos montados (esquema de
  `kuraka.config.yaml`, mapa de fases, formato de checkpoint/telemetría).
- **MINOR** — integración de un harvest: agentes nuevos, checks nuevos, cambios
  de comportamiento en agentes/skills. Es el bump típico de `/kuraka-harvest`.
- **PATCH** — correcciones sin cambio de comportamiento (typos, bugs de scripts).

## Cómo se evalúa una versión

`/kuraka-harvest` llena la sección **Resultados** de cada versión leyendo
`projects/*/cycles/*/meta.yaml` (agrupa por `suite_version`): nº de ciclos,
verdicts, señales de retrabajo en los RETRO (BLOCKERs tardíos, re-ejecuciones,
overrides nuevos que corrigen al framework). Menos retrabajo con la versión N+1
que con la N = la integración funcionó.

---

## Sin publicar (pendiente de bump por `/kuraka-harvest`)

- **La resolución de las observaciones es parte del ciclo Directo (guai-azure 3964, 2026-12-05)**: el ciclo cerró con
  2 revisores y «0 retrabajo»; después corrió el revisor del proyecto y se arreglaron 22 observaciones que ningún número
  vio. Ahora `kuraka-close`, en Directo: exige que cada revisor que no aprobó en su última ronda tenga sus observaciones
  en la tabla `## Observaciones de la revisión` del REQ y ninguna abierta (`--sin-observaciones-resueltas`); exige el
  informe de cada revisor de `workflow.revisores_extra` (`--sin-revisor-extra`); rechaza si el código cambió después de
  los últimos gates; avisa si el usuario aceptó antes de la última revisión; re-deriva la telemetría propia en cada
  cierre (un segundo cierre cuenta lo hecho después del primero) y lleva a `meta.yaml` `observaciones`,
  `observaciones_resueltas` y `rondas_revision` (`kuraka_common.review_status`, la misma lectura del panel). Directo §4
  lanza los revisores del proyecto con los demás; §5 va después de resolverlo todo. Panel 0.2.1: la cabecera de
  revisores suma «N/M resueltas en el ciclo».

- **El panel nunca se actualizaba (2026-12-04)**: Claude Code corre el plugin desde una copia en
  `<config>/plugins/cache/kuraka/kuraka-panel/<versión>/` y solo la renueva cuando cambia la versión; quedó en 0.1.0
  en las dos cuentas del usuario mientras el botón Aprobar y los conteos de revisores se arreglaban en el vault. Panel
  0.2.0; el montaje (`refresh_panel_caches`) corre `claude plugin marketplace update` + `plugin update` en cada cuenta
  con la copia vieja; `tests-vault` falla si el código del panel cambia sin subir su versión (`content-hash.json`).

- **Panel: los revisores muestran su avance (guai-azure 3964, 2026-12-04)**: cada tarjeta dice su ronda (`r2` toma el
  lugar de la primera), cuántas observaciones dejó por severidad («12 obs · 2 bloq 6 imp 4 men», leídas del resumen del
  veredicto, de la tabla de hallazgos o de los ítems `**B1.`) y cuántas van resueltas, leídas de la tabla nueva del REQ
  `## Observaciones de la revisión` que Directo §4 pide llevar al día. El veredicto en castellano («Veredicto: CAMBIOS
  REQUERIDOS», «Confianza ALTA») ya no sale «sin veredicto» y `APPROVED_WITH_MINOR` sale en verde. La cabecera dice
  cuántos revisores tienen cambios abiertos o «en verde».
  Corregido tras usarlo en 3964: con todas sus filas cerradas la tarjeta pasa a «✓ cambios resueltos» en verde (el
  informe guardado es literal y seguía diciendo «pidió cambios»); cuenta el formato «**IMPORTANT 1 · …**» con el
  resumen al final del informe (revisor-observaciones); «queda para otro ticket / decisión del usuario» cuenta como cerrada.

- **Revisión de GUAI-3964 (guai-azure, 2026-12-04)**: primera ronda, 0 ajustes, 2 subagentes, 315K tokens de
  subagentes (mediana anterior del proyecto: 10 y 1,56M). Dos fricciones corregidas: (1) `kuraka-gates` borra los
  `._*` de macOS (solo los que llevan la cabecera AppleDouble; salta `node_modules`/venvs) antes de los gates — el relevo
  anteponía un `find -delete` a cada comando y eso fue la mayoría de sus 8 pedidos de permiso (46 de 70 min esperando);
  (2) Directo §1 pregunta en el primer lote **qué dato decide** cuando el cambio aplica a algunos casos (campo exacto,
  qué sistema lo llena, valor real, tickets hermanos leídos antes): el criterio de 3964 cambió tres veces.

- **Permisos del relevo en guai-azure (GUAI-3964, 2026-12-04)**: el botón «Aprobar» del panel no dejó ni una respuesta
  (las 6 las escribió la sesión con `--aprobar`) y fallaba en silencio. Ahora el pedido sale de la lista al tocarlo, la
  respuesta se escribe con ruta absoluta y, si no se puede, responde con `kuraka-relevo --aprobar`; siempre avisa qué
  pasó. Nuevo **«Aprobar siempre»** (botón `s` del panel o `--aprobar ID --siempre`): la regla del comando queda en
  `.claude/directo/permitir.json` del proyecto (personal), la herramienta de permisos la usa al instante y las sesiones
  siguientes la reciben en su lista; nunca aprende lo prohibido. 5 de los 7 pedidos eran `/usr/bin/find`: un binario
  de sistema por ruta completa cuenta como su nombre. La lista suma `lsof`, `ps`, `pgrep`, `ruff`, `mypy`, `black`,
  `isort`, `pyright`, `eslint`, `prettier`, `tsc`, `jq`, `which` y utilidades de texto.

- **El montaje declara el panel Kuraka en el proyecto** (2026-12-04): el usuario tiene dos cuentas de Claude Code y
  no encontró el panel en la que nunca lo instaló. `kuraka-mount` escribe en `.claude/settings.local.json` (personal,
  excluido de git) el marketplace local `<vault>/mods` y `kuraka-panel@kuraka: true`; un plugin de ruta relativa en
  un marketplace de directorio se carga al abrir la sesión sin instalar nada y con cualquier `CLAUDE_CONFIG_DIR`,
  una vez aceptada la confianza de la carpeta (code.claude.com/docs/en/plugins/loading.md). `--sin-panel` lo quita y
  el «no» queda recordado; `--panel` lo vuelve a poner.

- **Fable se elige al montar** (2026-12-02): el usuario se quedó sin tokens sin saber que Fable — el modelo más caro,
  el doble que Opus — corría en todas las revisiones de juicio. `kuraka-mount.py --fable | --sin-fable` (también
  `kuraka mount|update`, `$KURAKA_FABLE`, la pregunta en terminal); sin respuesta, un montaje nuevo va SIN Fable y
  uno existente conserva lo que tenía (un manifest anterior a la opción cuenta como «con Fable» en los planes max).
  Sin Fable, todo tier que mapea a `fable` corre en `opus`. Queda en el manifest (`claude_fable`), lo respetan
  `detect_overrides` (no aparecen overrides falsos) y `validar-pr`, que toma su modelo de `claude_plan_models`.

- **Tras C21 en curso (editorial, 2026-12-02): 8 sesiones, ~US$ 50 de relevo, 36 permisos al usuario (8 vencidos, una
  sesión 5 h parada) y revisores corridos dos veces.**
  - `kuraka-permisos`: el cuerpo de un heredoc es DATO, no comandos (cada `cat > f <<'EOF'` se preguntaba); un heredoc
    SIN comillas con `$( )` sigue preguntándose (la shell lo ejecuta). Lista del relevo + `git add`, `docker
    run|stop|exec|inspect`, `cmp`, `uptime`, `xargs`, `stat`, `du`. `cp`/`mv`/`rm`/`sed -i`/`tee`/`touch`/`mkdir`/`ln`
    los aprueba la herramienta (no la lista de Claude Code) solo si ningún argumento toca `.claude/` y `rm` no es
    recursivo; `rm -r*` prohibido.
  - **El relevo no lanza subagentes** (`Agent`/`Task` prohibidos): una sesión `-p` que termina mata a los que lanzó en
    segundo plano — C21 perdió 3 revisiones. Nueva marca `--marcar revision`: la sesión interactiva lanza los
    revisores, guarda los informes y relanza el relevo para los arreglos. Pasadas 2 rondas, la marca se vuelve
    `usuario` con la pregunta (arreglar sin revisar / otro ticket / tercera ronda); `kuraka-close` avisa una `-r3`.
  - Skill: un HIGH que reaparece en el mismo archivo en la ronda 2 es un problema de diseño — se para y se propone
    rediseñar ese componente (C21: el lector de Excel sumó un HIGH nuevo en cada ronda). Un revisor que muere por el
    límite de uso de Fable se relanza UNA vez en Opus y queda escrito (C21 r3 se lanzó dos veces).
  - **Corte de contexto según el modelo**: 60 % de la ventana del modelo de la sesión (`kuraka_common.model_window`:
    1M para Fable/Mythos, los 5.x y Opus/Sonnet 4.6+; 200K para Haiku 4.5 y anteriores) → 600K en los actuales,
    antes 300K fijo; `workflow.corte_contexto` lo fija. Solo entre etapas. Cuenta de C21: un turno a 500K cuesta
    ~US$ 0,10 en Opus 5.5 y una sesión nueva ~US$ 3–4 en reorientarse, así que cortar solo paga si quedan 50+ turnos;
    C21 se partió en 7 sesiones cortadas a 175–250K. El relevo registra contexto y modelo de cada sesión y avisa si
    cortó por debajo del 80 % del corte; el GATES guarda `context_cut` y `session_model`; el panel muestra
    «contexto X de Y · modelo» y la marca `revision`.
  - **Modelo según lo que cuesta un error** (aprobado por el usuario): `migration-reviewer` fast → heavy (Haiku → Opus:
    una migración mala pierde datos, editorial C16 MIG-1) y `e2e-tester` fast → balanced (Haiku → Sonnet: decide si
    una pantalla funciona). Las sesiones del relevo, que escriben el código, van fijas en Opus
    (`workflow.relevo_modelo`), no en el modelo por defecto de la cuenta.

---

## [1.3.0] — 2026-12-01 (cuarto harvest, rama `mejoras/harvest-2026-11`)

Fuentes: 47 ciclos nuevos desde 2026-11-14 en 5 proyectos (editorialcesarvallejo 17, guai-agents-platform-azure 17,
estimator-v2 7, possuite 4, sie-integraciones 2), su capa y sus overrides. Los ledgers 6.9 casi no dieron señal (un
solo `falto-*` en todos los proyectos): lo integrado sale de lecciones, review-checks y RETROs. Entra también todo lo
que estaba en "Sin publicar" (tercer harvest del 2026-11-27, Directo + relevo + permisos + panel, y las correcciones
tras C20b/C20c), cuyas entradas siguen debajo tal como se escribieron. 16 ítems aprobados uno por uno.

### Cambiado — revisores
- **`code-reviewer`: piso de severidad.** IMPORTANT como mínimo lo que hace que el sistema diga algo falso o decida
  mal (un 503 «reintentá» ante un fallo permanente, un texto que anuncia una acción sin salir del predicado que la
  decide) y una escritura perdida entre dos escritores sin cerrojo aunque la ventana sea chica. Una «limitación
  conocida» baja solo con la aceptación escrita de un humano (guai-azure #378: dos MINOR fueron bloqueantes; #366:
  la carrera se reprodujo 4/150).
- **`code-reviewer`: cada MINOR lleva destino** (`→ aplicar` / `→ contestar en la PR` / `→ fuera de alcance`); un
  arreglo a medias es ABIERTO (guai-azure #378: los 4 MINOR volvieron como observaciones humanas).
- **`code-reviewer`: código `[NUEVO]` vs `[MOVIDO de base:f:l]`** por contenido, no por ruta (guai-azure #380, #366).
- **`security-reviewer`: una guarda de entrada ensanchada = ruta MODIFICADA** aunque el cuerpo no cambie; se lee el
  cuerpo y se sondean los escritores de la credencial (editorial C14 SEC-1 HIGH). Pesa más en Directo, cuya revisión
  lee el diff.
- **`migration-reviewer`: contar-y-actuar toma el lock ANTES de contar**, reproducido con dos sesiones; una
  migración citada como patrón se ataca antes de copiarla (editorial C16 MIG-1 HIGH).
- **`e2e-tester` regla 21: cada spec nueva se corre aislada** antes de entregarla, o `NO EJECUTADA` en la primera
  línea (editorial C13: 3/3 en rojo aislada, fix-run de 91K).
- **`test-engineer` + `rules/19`: un oráculo tiene que poder fallar**; «sigue verde sin editarla» es `[PREDICCIÓN]`
  hasta revisar localizadores y navegación (editorial C15).

### Cambiado — flujo
- **Directo §1: un estado NUEVO trae su tabla actor × acción** y el grep de las guardas que admiten estados
  (guai-azure 3583: dos casos salieron recién en validar-pr).
- **Ronda §4: lo que la revisión del delta encuentra fuera de la tabla no se arregla en bloque**: se muestra al
  usuario por zona y elige (guai-azure: un extra abrió 3 rondas y ~600K).
- **`cambio-alcance` que agrega superficie de despliegue/red/auth reabre su gate** (6.7 y 5.5 en el delegado;
  `security-reviewer` en Directo) — estimator-v2 S05/S06A: un compose de la 6.9 expuso una API sin auth a la LAN.
- **Lint y formateador limpios antes de `testlock lock`** (estimator-v2 S05/S06A: unlock + fix-run de 76K por un
  import desordenado). Ahora también en Directo, que bloquea sus pruebas de aceptación.
- **`/kuraka-update` con un ciclo abierto avisa** que lo nuevo aplica desde el próximo ciclo, y `kuraka-close`
  aplica las exigencias de Directo de 1.3.0 solo a ciclos que empezaron con 1.3.0 o posterior (possuite
  REQ-20261111: reglas y fase 3.95 llegaron a mitad de ciclo).

### Añadido
- **Plan Claude `max-plus`** (`kuraka-mount.py --plan max-plus`): balanced → Opus, fast → Sonnet. possuite copió 11
  agentes enteros para cambiar la línea `model:` y las copias quedaron congeladas en texto viejo.
- **`kuraka-backup`: un archivo del store que se achica a menos de la mitad se guarda antes en
  `state/pisados/<fecha>/`** y se avisa (guai-azure GUAI-3583 FD-41: un stash pegó un checkpoint de 3 KB sobre el de
  17 KB). Git reescribe los archivos restaurados, así que la fecha no distingue viejo de nuevo; el tamaño sí.

### Corregido
- **`rules/20` deja de imponer rutas de PetSuite** a todos los proyectos (`RealSchemaFixtures.php`,
  `petsuite_backup.sql` quedan como ejemplo) y suma el punto 4: código que corre en OTRO motor (Lua de Redis, SQL
  crudo) se prueba contra el motor real (possuite RT-1: refresh 503 con la suite verde, 6 fakes de `eval`).
- **`rules/17` T10-S: 30–50K → 60–90K.** El arranque de un agente ya cuesta ~70K (estimator-v2: 3 re-runs mínimos de
  1 tool use, 70–76K); cada re-run mínimo salía «fuera de presupuesto».

### No integrado (a pedido, por débil o por congelar)
- Modelo alternativo cuando `fable` llega al límite (degrada un gate en silencio; 1 ocurrencia), barrido de la
  «clase» de un defecto de textos, calibrar literales contra el validador real, los cambios a `story-refiner` /
  `po-analyst` del ciclo delegado (1 ocurrencia cada uno) y una skill `revisar-pr` genérica (guai-azure): función
  nueva, se congela.

### Store (higiene)
- Borrados 794 archivos AppleDouble (`._*`) de `projects/`.
- **Pendiente en los proyectos (no hecho: son consumidores):**
  - possuite/claude: 13 overrides son copias viejas que solo cambiaban `model:` → montar con `--plan max-plus` y
    limpiar. `pr-writer` está CONTAMINADO («PR para guai-agents-platform-azure»): genera PRs con el repo equivocado.
  - editorial: 5 copias viejas (llimpi, arki, kuraka-wizard).
  - estimator-v2: `skills/kuraka.md` viejo; `po-analyst` y `test-engineer` redundantes con su capa.
  - possuite/camisassis antigravity: paquetes de terceros (hallmark, modern-web-guidance) — ruido para el harvest.

### Resultados
_pendiente_

- **Lo que el ciclo delegado hacía por rol y Directo había perdido (2026-12-01).** Comparativa delegado (C01–C16) vs
  Directo (C18–C20c) en editorial: Directo es 6–18× más barato a igual calidad, pero perdió cuatro protecciones.
  `kuraka-close` las exige ahora en Directo, cada una con su dispensa del usuario:
  - Pruebas de aceptación en rojo y BLOQUEADAS antes del código (`kuraka-testlock lock`; ningún ciclo Directo lo
    hizo): `--sin-pruebas-bloqueadas`.
  - `e2e-tester` cuando el cambio toca pantallas (5 de 8 aceptaciones Directo fueron "delegadas"): `--sin-e2e`.
  - `architect-reviewer` sobre el REQ antes del código si el ciclo es L o trae migración: `--sin-diseno`.
  - Tamaño: el REQ estima `## Tamaño estimado`; `kuraka-gates` mide las líneas del ciclo en cada corrida
    (`lineas_ciclo`) y avisa `✂ alcance` sobre `workflow.max_lineas_ciclo` (2000). C20/C20b: 4.700 líneas.

- **Tras C20c (editorial, 2026-11-30): el ciclo quedó 86 min parado esperando una suite que nunca arrancó.**
  - `kuraka-gates`: una suite que el proyecto rechaza por equipo ocupado (exit 75 / `OCUPADO`) se reintenta hasta
    `workflow.busy_wait` s (600) y, si sigue ocupada, queda `busy` — ni rojo ni verde. La sesión había armado su
    propio bucle de espera, leyó mal `vm.loadavg` y terminó el turno esperando para siempre.
  - `--solo` acepta un gate (`frontend.test_cmd`) y conserva los demás del último registro sobre el mismo código:
    repetir el frontend ya no relanza los 10 min del backend.
  - La duración de una suite es la mediana de sus 3 últimas corridas, no el peor registro histórico (la suite del
    backend seguía "tardando 58 min" después de bajar a 10).
  - `kuraka-close` NO cierra con un registro de gates rojo, ocupado o previo a la revisión (`--sin-gates-verdes
    "motivo"` = dispensa del usuario). C20c cerró sobre un registro rojo con la corrida verde en un log temporal.
  - Skill Directo: las suites solo por `kuraka-gates`; nunca terminar el turno esperando un proceso sin límite.

- **Tras el diagnóstico de C20b (editorial, 2026-11-30).**
  - `kuraka-permisos`: un comando compuesto (`cd … && pytest … > log 2>&1; echo "exit=$?"`) cuyas partes ya están
    todas en la lista del relevo se aprueba solo, con una línea en `auto.jsonl`; lo prohibido se rechaza; se pregunta
    solo lo que ninguna lista resuelve (edición en `.claude/`, comando desconocido, `$( )`, redirección a `.claude/`).
    Los 15 pedidos de C20b (139 min de espera) habrían sido 0; de sus 438 comandos Bash, 388 pasan solos.
  - `e2e-tester` fuera del relevo: sus subagentes no tienen Bash sin supervisión (C20b: 0 de 5 escenarios, LOW). El
    relevo deja `## Para recorrer con pantalla` y la sesión interactiva lo lanza tras `listo`.
  - `kuraka-mount`: la fusión de hooks decide hook por hook. Un hook del proyecto en el mismo grupo que uno de Kuraka
    (`block_rewriters` junto a `gate_integrity` bajo `Bash`; `handback_guard` en `SubagentStop`) se borraba en cada
    montaje.

- **Permisos del relevo aprobados por el usuario (`kuraka-permisos.py`).** Lo que las listas del relevo no resuelven
  ya no se rechaza: la sesión `claude -p` usa `--permission-prompt-tool` con un servidor MCP del vault que deja el
  pedido en `.claude/directo/<REQ>.permisos/` y espera la respuesta (30 min; sin respuesta, rechazo con motivo y el
  cambio va a `## Para aplicar al cerrar`). Se aprueba con los botones del panel `kuraka-panel` o con
  `kuraka-relevo.py --aprobar|--rechazar`. Verificado con una sesión `claude -p` real: una edición en
  `.claude/project/` (archivo sensible, que antes se rechazaba siempre) esperó, se aprobó desde otra terminal y se
  aplicó. Sin verificar: que una espera de 30 min no la corte el límite de las llamadas MCP (se fija
  `MCP_TOOL_TIMEOUT`).

- **Relevo en vivo (editorial C20b, 2026-11-30).** `kuraka-gates`: una suite diferida ya no cuenta como roja ni
  frena la siguiente (la de frontend, 45 s, quedó sin correr «porque un gate rápido está en rojo»), y la retención
  es por suite: solo espera la que es lenta según sus propios registros. `skills/kuraka-directo.md`: una sesión de
  relevo no puede editar `.claude/` (Claude Code lo trata como sensible y ninguna regla de permisos lo abre,
  verificado con `claude -p`); esos cambios van a `## Para aplicar al cerrar` y los aplica la sesión interactiva,
  en vez de frenar el relevo como «te necesita».

- **`skills/kuraka-directo.md` §0: el preflight es la PRIMERA llamada, antes de leer código o documentos.** Un ciclo
  (editorial C20b, 2026-11-30) leyó código varios minutos antes de abrirse: sin preflight ni declaración el ciclo
  no existe para el guard, el reloj, el gasto ni el panel de Kuraka (mod en desarrollo, que ahora avisa de una
  sesión de Kuraka trabajando sin ciclo abierto).

- **Relevo: el ciclo Directo sigue solo en sesiones nuevas (`kuraka-relevo.py`, `kuraka relevo`).** C20 necesitó
  cuatro sesiones con `/clear` y `--continuar` a mano. Ahora la sesión interactiva hace §0–§1 con el usuario y lanza
  el relevo en segundo plano; el relevo abre sesiones `claude -p` con contexto limpio, cada una marca qué sigue
  (`continuar` / `usuario` / `listo` / `cerrado`) y el relevo se detiene cuando el ciclo necesita al usuario
  (preguntas en el REQ, §5). Requerimientos divididos: `--partes`, en paralelo con un worktree por parte solo si
  declaran `rutas` sin solaparse, sin migración y con el código commiteado; si no, en secuencia. El `✂` de
  `kuraka-gates` y el `[continuar]` del preflight ahora mandan lanzar el relevo, no pedir `/clear`.
  Verificado con `claude -p` real: permisos (edición sí, `git commit`/`push` no), id de sesión propio, y que la
  sesión espera tareas en segundo plano y subagentes antes de salir. Hallazgo: los permisos sin supervisión
  rechazan comandos con variables de shell, así que las sesiones de relevo escriben rutas literales.
  Sin verificar: un ciclo real completo; worktrees paralelos con docker compose compartido.

- **Cierre de C19b (editorial, 2026-11-29): 8 h 07, ~4 h 15 en seis suites completas, sesión de 814K.**
  - `kuraka-gates --pre-revision`: la corrida previa a la revisión NO arranca una suite lenta (más de 5 min en
    los registros del propio proyecto); corre una sola vez, después de los arreglos. C19b la corrió antes (49 min)
    y después (58 min). `kuraka-close` avisa si el último registro es el previo a la revisión.
  - `workflow.smoke_cmd`: gate rápido de pruebas de registro, entre lint/tipos y las suites; un rojo las detiene.
    Sin él y con suite de más de 10 min, el script lo sugiere. (Dos corridas de 48 min fueron tres pruebas de registro.)
  - Corte que no se puede saltar: una sesión de más de 300K no arranca una suite lenta (`⏸ … ✂`, sale 1;
    `--sin-corte`), y `kuraka-preflight --req` sin `--tests` FALLA con `[continuar]` si es la misma sesión pesada
    (`--misma-sesion` es decisión del usuario). El skill manda detenerse y pedir `/clear`: C19b se reanudó dos
    veces en la sesión que debía cortarse.
  - `skills/kuraka-directo.md`: §3 usa `--pre-revision`; §4 espera todos los reportes, arregla y lanza los gates
    completos en segundo plano mientras el usuario valida.

- **Lo que costó el tercer ciclo Directo (editorial C19b, 2026-11-29).** 5 h 29 hasta los gates, ~3 h 15 en
  cinco suites completas de backend de 36–49 minutos.
  - `kuraka-gates`: antes de las suites nombra las lecciones que el DIFF activó y el ciclo no había recibido
    (sale 1 una vez). El oficio corre antes de que exista código: `LL-011` tenía alcance por ruta, no llegó, y
    tres pruebas de registro sin actualizar costaron dos suites completas.
  - `kuraka-gates`: guarda la salida completa de cada gate y muestra las pruebas fallidas. La sesión repitió
    una suite de 48 minutos solo para saber cuáles eran.
  - `kuraka-gates` y `kuraka-oficio`: el aviso de corte `✂` sale también en rojo y antes de construir; el
    skill pide los gates rápidos al final de cada capa. La sesión se midió por primera vez con 692K.
  - `kuraka-preflight --tests`: toma como línea base el último verde completo sobre el mismo código (huella
    de contenido `code` en `GATES-*.json`; `--sin-reusar` la mide). Sin `workflow.gate_timeout`, el límite se
    aprende de lo que ya tardaron los gates del proyecto: la línea base se cortó a los 900 s y se repitió.
  - Archivos sin seguimiento listados uno por uno (`git status -uall`): un directorio nuevo no activaba rutas.

- **Memoria con alcance, consultable y con caducidad (2026-11-29).** Origen: editorial tenía 54 lecciones y una
  capa de ~49 K palabras, todas con alcance por AGENTE y ninguna por código.
  - Lecciones con `paths:` / `keywords:`: `kuraka-oficio --req` solo lista las que el cambio activa (archivos
    cambiados, `--archivos`, rutas y texto del REQ). Sin alcance declarado, se listan como antes.
  - Lecciones con `modos: [delegado]` (prompts del orquestador, freeze, entregas de agentes): Directo y Ronda
    no las reciben y `caducas` no las juzga por no entregarse ahí.
  - `kuraka-memoria.py buscar`: índice FTS5 de lecciones, retros y ajustes de todos los proyectos del store;
    `kuraka-oficio --req` sugiere hasta 3 lecciones de OTROS proyectos.
  - Registro de uso (`lessons-learned/USO.json`): entregas por ciclo y `sirvio`; `caducas` lista las que no sirven
    en N ciclos (`--archivar` las mueve a `archivo/`) y las que sirvieron 2+ veces, candidatas a chequeo.
  - `sugerir-rutas`: propone `paths:` desde las rutas que cada lección nombra; no escribe sin `--aplicar`.

- **Directo tras el segundo ciclo real (editorial C19a, 2026-11-28: 13,9 M ponderados, 3 h 55 min, 0 bloqueantes).**
  El proceso se cumplió; el costo no bajó (contexto de 71 K a 685 K, 87 M de lectura de caché) y el 68 % del tiempo
  fue esperar cinco corridas de una suite de 32 minutos.
  - `kuraka-gates`: gates baratos primero y la suite no arranca con uno en rojo (`--todo` lo fuerza); mide el
    contexto de la sesión y avisa el punto de corte (≥ 300 K) con `/kuraka-directo --continuar <REQ>`.
  - `workflow.gate_timeout` en el config (preflight y gates); una línea base cortada por tiempo ya no pasa por roja.
  - `kuraka-preflight` re-corrido sin `--tests` conserva la línea base medida y agrega la sesión.
  - `orchestrator_guard`: acepta toda sesión que el preflight registró (continuar un ciclo en sesión nueva) y
    **lee también Bash** — redirecciones, `sed -i`, `cp`/`mv`, scripts en línea que abren un archivo para escribir.
    C19a hizo 70 de 74 ediciones de código por Bash; reproducidas contra el detector, 64 quedan cubiertas.
    Riesgo: la detección es estática; un falso positivo se salva con `ALLOW-ORCH-WRITE`.
  - `skills/kuraka-directo.md`: editar con Edit/Write, pruebas enfocadas mientras se construye y suite completa dos
    veces, salida larga a archivo, sección `## Estado` y continuación en sesión nueva.

### Tercer harvest — correcciones de medición y de gates (2026-11-27, rama `mejoras/harvest-2026-11`)

Origen: 29 ciclos nuevos en 5 proyectos (editorialcesarvallejo, estimator-v2,
guai-agents-platform-azure, possuite, sie-integraciones). Sin bump: se integra
en la rama y se valida antes de fusionar.

#### Corregido
- **`find_ajustes` emparejaba por fecha o por fecha+ticket** (estimator-v2
  FD-14, azure): dos REQ del mismo día y las rondas -R2/-R10 de un ticket
  compartían libro; el `aceptar` de uno caía en el otro y ambos quedaban
  `primera-ronda`. Ahora: nombre exacto o extensión en un límite `-`, y un
  empate devuelve "sin libro".
- **Etiqueta de aceptación con las rondas reales** (4 proyectos): era
  `tras-{max(ronda, 2)}-rondas`. Vocabulario: `primera-ronda`, `con-ajustes`
  (ajustes resueltos en la ronda 1), `tras-N-rondas`, `delegada`.
- **`kuraka-close` atribuía al ciclo los agentes de otras sesiones del día**
  (azure: 102 corridas y 14,6M en un ciclo de 6 y 675K): `kuraka-preflight`
  registra `sessions` (`CLAUDE_CODE_SESSION_ID`) y el cierre filtra el
  HOOK-LOG por ellas (`--session` para forzar). Sin marca de inicio y con
  varias sesiones en la ventana, no deriva telemetría.
- **`output_validate.py` validaba el transcript de la sesión padre**
  (editorial F-42: 25 paradas para 17 entregas): lee `agent_transcript_path`
  y juzga el `input.message` del último `SubagentHandback`.
- **Detector de overrides** (possuite, camisassis: 485 de 510 archivos del
  store eran ruido): fuera los packs que gobierna `skills-lock.json` y el
  contenido anidado de un skill sin baseline; manifest e historial se
  consultan para la forma plana y la de directorio del skill.
- **`mode` en `meta.yaml`** normalizado a un conjunto fijo
  (`kuraka_common.normalize_mode`; el texto libre queda en `mode_raw`).

#### Añadido
- **`kuraka-testlock.py verify --all`** (estimator-v2 FD-21, azure FD-37): los
  gates verifican los locks de TODOS los ciclos; los que ya estaban rotos al
  abrir el ciclo (`testlock_baseline` del preflight) se avisan sin bloquear.
  `unlock` exige `--aprobado-por user` y `--cita`.
- **`kuraka-ajuste.py aceptar --delegada "<frase>"`** (editorial F-35/F-45):
  la validación que el usuario devuelve sin probar queda como `delegada` y
  `kuraka-close` la avisa.
- **`workflow.pre_review_cmd`** en el config-schema (azure FD-30, 5 retros):
  checker mecánico del proyecto en el Gate 4, antes de la revisión.

#### Cambiado (una línea cada uno)
- `skills/kuraka.md`: el requisito pegado se guarda en `sources/` y se pasa la
  ruta (estimator-v2 LL-016); el orquestador persiste los informes de los
  revisores, que no tienen `Write` (3 proyectos); el arreglo de un
  CRITICAL/HIGH vuelve a la sonda que lo reprodujo (editorial F-46).
- `subagent-hygiene` §4: formateadores solo sobre los archivos propios.
- `rules/23` §1: `git add -A` antes de mutar (possuite FD-9, editorial F-37).

#### Añadido — modo Directo con revisión (2026-11-27)
- **`skills/kuraka-directo.md`** (solo Claude; `/kuraka-directo` o `/kuraka …
  --modo directo`): la sesión principal pregunta en una sola tanda, acuerda los
  escenarios de prueba manual, implementa todo el cambio y pasa el diff a UN
  `code-reviewer` (seguridad y migraciones por disparador); 6.9 y `kuraka-close`
  como siempre. Sin historias, plan de tests, freeze, developers ni
  final-auditor. No fija `model:`: escribe el código el modelo de la sesión.
  Origen: experimento de repetición de 3 ciclos cerrados (estimator-v2 S07/S08,
  azure GUAI-3583) con juez ciego — a igual modelo, calidad equivalente y 6–18×
  menos costo; el modelo que escribe el código movió la calidad más que el
  proceso (n=3). El ciclo delegado no cambia: el modo existe para compararlos.
- **`orchestrator_guard`**: excepción para un ciclo Directo activo
  (`.claude/directo/<REQ>.json`), atada a la sesión.
- **`kuraka-close` mide la sesión principal** (`sesion_entrada`,
  `sesion_cache_escritura`, `sesion_cache_lectura`, `sesion_salida`,
  `sesion_turnos` en `meta.yaml`), leída del transcript de las sesiones que
  registró el preflight. Vale para todos los modos: el orquestador de un ciclo
  delegado pesa cerca de la mitad del costo y ninguna telemetría lo mostraba.

#### Corregido — Directo tras su primer ciclo real (editorial C18, 2026-11-28)
C18 (L, ~4.800 líneas) costó 14,3M ponderados frente a 25,2M de C16 delegado (M,
~2.700 líneas), con aceptación en primera ronda. Tres reglas del modo dependían
de la memoria del modelo y no se cumplieron; ahora las cumple un script:
- **Preflight antes de escribir código**: `orchestrator_guard` niega la
  excepción de Directo hasta que exista `PREFLIGHT-<REQ>.json` (C18 lo corrió
  22 min tarde y sin línea base: el cierre midió 128K de salida de 252K reales).
- **Segunda pasada tras un bloqueante**: `kuraka-close` no cierra un ciclo
  Directo si un informe en `reviews/` trae una fila BLOCKER/CRITICAL y ese
  revisor corrió una sola vez (`--sin-segunda-revision "motivo"` lo exime). En
  C18 los arreglos de RLS y de la migración quedaron sin revisar.
- **Gates antes de la revisión**: el skill los registra en la declaración
  (`gates`) y el cierre avisa si faltan o hay alguno en rojo (los 3 bloqueantes
  del revisor de código de C18 eran tests existentes rotos).
- **Sesión cargada**: `kuraka-preflight --req` mide el contexto de la sesión y
  avisa por encima de 150K (C18 corrió tras un discovery: ~420K por turno, 82%
  del costo).

#### Añadido — Directo: oficio por capa, gates medidos, chequeo previo a la PR y modo de ronda (2026-11-28)
Origen: el hueco de oficio que dejó el modo, y el análisis de 400 PRs de
guai-agents-platform-azure (clasificadas una por una las observaciones de #366,
#378 y #394 y de seis PRs de otros autores). Dato central: el 60% de las
observaciones de las dos PRs con más rondas (12 y 8) eran sobre código escrito
DURANTE la revisión; por línea, esas PRs reciben menos observaciones que el resto.
- **`kuraka-oficio.py`** — lista qué leer antes de implementar según las capas
  tocadas: reglas del developer, añadidos del proyecto para ese agente, lecciones
  que le aplican, convenciones y checks del revisor. Directo no cargaba nada de
  eso (editorial: 65 archivos, ~53K tokens, una vez por ciclo).
- **`kuraka-gates.py`** — corre los gates del config + `workflow.pre_review_cmd`
  y escribe `checkpoints/GATES-<REQ>.json`. `kuraka-close` lee ese archivo; los
  gates tecleados por el modelo quedan como respaldo y se avisan.
- **`kuraka-prcheck.py`** — antes de pedir revisión humana: tamaño y tickets
  mezclados, crecimiento desde que se pidió revisión (`--marcar-revision`),
  restos del proceso en las líneas añadidas y en la descripción, cabezas de
  migración y choques con las PRs abiertas (`--prs`). Sobre la rama GUAI-3647
  marcó 11.359 líneas y 55 restos.
- **`skills/kuraka-ronda.md`** (solo Claude; `/kuraka-ronda` o `--modo ronda`) —
  responder una revisión humana: tabla observación → decisión acordada una vez,
  arreglo mínimo con test en rojo, sin refactors ni alcance nuevo, revisión
  independiente del delta SIEMPRE, y `kuraka-prcheck` antes de subir.
- **`skills/kuraka-directo.md`**: paso de oficio; decisiones de negocio ya
  tomadas como tabla `decisión → dónde se cumple`; un asunto por PR; concurrencia
  diseñada una vez y probada con dos sesiones; nada del proceso en el código;
  `e2e-tester` si hay pantallas; alcance congelado al pedir revisión.
- `config-schema`: `workflow.pr.max_lines`; `pre_review_cmd` también en el JSON.

#### Cambiado — regla 17 con `paths:`
- `rules/17` declara `paths:` (los skills y el comando del orquestador): sin
  eso Claude Code la cargaba en CADA subagente (~7K tokens × invocación). El
  comando `/kuraka` ahora dice «Read and apply». **A verificar en el piloto**
  con `/context` dentro de un subagente: que la regla ya no aparezca y que el
  orquestador la siga teniendo.

#### Pendiente (no hecho en esta rama)
- Limpieza del store (overrides obsoletos de editorial, possuite/claude,
  sie-v2 y los packs ya snapshotteados): borra datos y toca proyectos;
  requiere confirmación.
- `archive_cycles` crea un ciclo por nombre de RETRO: un RETRO duplicado con
  otro nombre ocupa dos directorios (azure GUAI-3520 / -R2).
- `sin-registro` sigue siendo aviso, no bloqueo, en `kuraka-close`.

### Tiempo de ciclo — los agentes de juicio escriben menos (2026-11-14)

Origen: medición turno por turno de estimator-v2 S04/S05. El tiempo de un ciclo
es texto generado (herramientas <10%): en S05 la planificación fue el 51% de
116 min, con 2.741 líneas de documentos para 2.347 de código. Estimación (no
medida aún): planificación de 59 a ~25 min en un ciclo M.

- **po-analyst**: pasada de preguntas — con ≥1 pregunta que cambie contrato/AC/
  oráculo termina tras Summary + Scope + Open Questions y los documentos se
  escriben UNA vez con las respuestas; presupuesto de líneas por tamaño (REQ,
  story, test plan); un dueño por dato; casos INTERNAL de una línea.
- **architect-reviewer / schema-freeze**: el freeze congela contratos, no
  implementación (sin cuerpos de función ni código de tests); presupuesto de
  líneas; tabla `## Supersedes` en vez de devolver correcciones de redacción a
  po-analyst; checklist empírico acotado a los seams que existen.
- **final-auditor / run-audit**: parches de capa aplicados con edición directa
  y una línea en el RETRO; telemetría copiada, no re-derivada; presupuesto.
- **code-reviewer**: los gates de la fase 4 se citan, no se re-ejecutan.
- **test-engineer (3.95)**: escribir todos los archivos y correr lint/tests una vez.
- **subagent-hygiene §11–§13** (todos): editar en vez de regenerar o generar
  scripts de aplicación; el tiempo es la salida; lotes y un solo gate.
- **Orquestador** (`skills/kuraka.md`, `rules/17` T10.d): preguntas primero;
  respuestas y deltas textuales sobre `docs/` los aplica él con ediciones;
  el freeze gana; `size:` en todo prompt; `effort: medium` para los agentes de
  juicio en ciclos S/M sin seam de riesgo.
- **A medir en el próximo harvest**: minutos y tokens de salida por agente en
  ciclos M posteriores vs S05; retrabajo en fase 5 (riesgo: un freeze más corto
  o esfuerzo medio que deje pasar defectos).

Origen: análisis de los 294 ciclos archivados (2026-11-14). Tres huecos sin dueño
determinístico; los tres se cubren con scripts, sin tocar agentes.

### Corregido
- **Telemetría del hook: 869 de 869 filas con `total_tokens` null (9 proyectos).**
  Causa real, verificada con payloads capturados de Claude Code 2.1.325: los
  subagentes se lanzan en segundo plano y la respuesta de `PostToolUse` es solo un
  acuse `async_launched`, sin costo. Los dos arreglos anteriores (más nombres de
  clave) no podían funcionar. `hooks/telemetry_append.py` ahora escribe dos filas
  por subagente unidas por `agent_id`: `launch` al lanzar y `stop` en
  `SubagentStop`, con el costo leído del transcript del agente (uso deduplicado
  por id de mensaje; espera hasta 1,5 s a que entre el último turno y, si no
  entra, marca `partial` para que `kuraka-close` lo recalcule). Un `launch` sin
  `stop` = agente que nunca terminó. Cableado: matcher `Task|Agent` +
  `SubagentStop`. Probado en vivo con el hook montado.
- `kuraka-doctor [telemetry]`: distingue hook viejo, hook sin conectar a
  `SubagentStop`, lanzamientos sin ningún `stop`, y `stop` sin tokens. Las filas
  viejas dejan de dar hallazgo una vez montado el hook nuevo.

### Añadido
- **`kuraka-preflight.py`** (fase 0, 0 tokens): estado de git, gates del config
  reales y ejecutables (binario en PATH, target de Makefile), `.env` vs
  `.env.example`, dependencias, docker y puertos del compose, heads de alembic y
  — con `--tests` — la línea base de tests antes de tocar nada. Con `--req`
  escribe `checkpoints/PREFLIGHT-<REQ>.json`: marca de apertura del ciclo
  (`started_at`, modo, tamaño). Qué mejora: 118 de 295 RETROs mencionan el
  entorno, descubierto por agentes en fase 4 o 6.
- **`kuraka-close.py`**: un solo gate de cierre — veredicto del RETRO,
  aceptación del usuario (6.9), tests bloqueados intactos, telemetría conciliada
  contra HOOK-LOG (y DERIVADA de él si el orquestador no la escribió) y backup.
  `--abandonar --motivo` cierra un ciclo sin RETRO con veredicto `ABANDONED`;
  `--list` muestra los abiertos. Qué mejora: 132 de 294 ciclos sin veredicto, 98
  sin telemetría, ~100 abiertos sin poder distinguir abandono de olvido.
- **Métricas por ciclo en `meta.yaml`**: `mode`, `size`, `invocaciones`,
  `retrabajo`, `tokens_total`, `telemetria` (`curada` | `hook`), derivadas de la
  telemetría por `kuraka_common.cycle_metrics` en cada backup (rellena también
  los ciclos ya archivados: 175 con datos). La telemetría curada gana `size` al
  tope y `rework: true` por corrida. Qué mejora: sin esto dos versiones de la
  suite no se podían comparar.
- CLI: `kuraka preflight` y `kuraka close` (bash y Windows).

### Cambiado
- `skills/kuraka.md`: preflight de entorno antes del primer agente (fila "Phase
  0" en Workflow Status); la fase 7 cierra con `kuraka-close.py`.
- `skills/kuraka-policies.md`: los números de cada corrida se toman de la fila
  `stop`, nunca se estiman.

### Resultados
_pendiente_

---

## [1.2.0] — 2026-11-14 (segundo harvest)

Fuentes: ~260 RETROs nuevos desde 2026-08-01, 14 proyectos con material (capa +
overrides). Todo lo que estaba en "Sin publicar" (Lite v2, Ultra Ahorro, olas de
integración Claude, doctor/merge, overrides por plataforma, reglas 20–23…) entra
también en esta versión; sus entradas siguen debajo, tal como se escribieron.

### Corregido — regresión de `8a9fe8b` (2026-08-12)
- **`rules/16-agent-backup.md`** restaurada: `8a9fe8b` la había devuelto a la
  versión sie_v2 con `rsync -a --delete` hacia el vault compartido, montada en
  todos los proyectos (kuraka-control FD-16 en 8 RETROs; sie-integraciones FD-5).
  Vuelve a: solo el orquestador, solo `kuraka-backup.py`, nunca `--delete`.
- **`kuraka-policies`**: repuestas "Role lock", "Git is READ-ONLY for
  review/verify subagents (HARD)" y "RTK token saver" (P2 de 1.1.0); guai las
  parcheaba a mano en 9/11 appends tras un `git merge` real lanzado por un revisor.
- **`rules/17`**: repuestos P4 (re-scope invalida el digest), P5 (T10.b/c),
  P6 (entorno de la reproducción). **`skills/kuraka.md`**: repuestos P7 (re-sondeo
  de entorno por gate en 3.9), P12 (smoke del usuario como gate, `PENDING-SMOKE`),
  P15 (contratos congelados nunca parafraseados; configs con su parser real).
- **`kuraka-mount.py` montaba solo las reglas 16–19**: las 20–23 (commit
  `2964226`) nunca llegaron a ningún proyecto aunque 3 agentes citan `rules/23`.
  La lista vive ahora en `kuraka_common.FRAMEWORK_RULES` (mount + gitignore + doctor).
- **`commands/run-tests.md`, `clean-cases.md`**: sin `cd sie_v2`; raíz del repo / config.

### Corregido — infraestructura
- **`hooks/telemetry_append.py`** — `total_tokens`/`duration_ms` salían null en
  el 100% de las filas (guai, azure 77/77, possuite 81/81, sie-integraciones,
  petsuite, piscosdalston, editorial): `extract_usage()` lee el uso estructurado
  (camelCase/snake_case/`<usage>`) antes del regex. `kuraka-doctor` avisa si el
  HOOK-LOG es todo-null (hoy: 7 proyectos).
- **`aggregate-telemetry.py`** — etiquetas `1+2+2.5` acreditan cada fase
  (editorial 9/9, piscosdalston: deudas falsas 39→10 y 4→1); fases del
  orquestador cubiertas por una entrada `agent: orchestrator*`; `"unknown"` ya no
  rompe el script (guai FD-13); `budget_ok` calculado contra los topes S/M/L.
- **`hooks/gate_integrity.py`** — detección de pipe limitada al segmento del gate
  (`;`, `&&`, `||`, salto de línea) y consciente de comillas (guai FD-8 en 5
  ciclos, editorial F-1, kuraka-control FP-1); `TODO`/`TBD`/vacío no es gate (azure FD-5).
- **`kuraka_common.archive_cycles`** — re-copia cuando el contenido cambió
  (possuite FD-4, sie-integraciones FD-7: un RETRO corregido se perdía con exit 0).
- **`kuraka-backup.py`** — respalda instrumentos del proyecto (`rules/` propias,
  `scripts/` fuera de git) en `projects/<slug>/{rules,scripts}/`; diagnóstico de
  `PermissionError` con dueño + `chown` (guai FD-12); separa "validado" de "nada
  que validar". **`kuraka-doctor`**: hallazgos `[instruments]` (guai FD-1/4, 11
  ciclos) y `[gates]` de relleno.
- **`RETRO-LATEST`** con `ln -sfn`, nunca `cp` sobre el symlink (`final-auditor`,
  `run-audit`) — un stub de 166 B pisó un RETRO de 31 KB (guai FD-16, 2 incidentes).
- **`rules/17` T7.1** sin comandos de gate de un proyecto: se leen del config
  (possuite FD-1, azure FD-8). Escrita la sección **"Definition of green"** que
  `rules/17` citaba y no existía (guai FD-6): `gates_measured_at` = HEAD,
  recrear contenedores tras cambio de dependencias, un runner por host.

### Añadido
- **Agent binding (HARD)** en `skills/kuraka.md` + `commands/kuraka.md` +
  check de `final-auditor`: `subagent_type` exacto, nunca genérico, sin `model:`
  (possuite, sie-v2 DD-1530: todas las fases como `general-purpose`).
- **`agents/contexts/subagent-hygiene.md`** — contrato transversal: sin
  recursión a kuraka, git solo-lectura para revisores, scratchpad propio,
  ningún job en background al cerrar, nunca texto con forma de notificación,
  `test -s` del output, exits literales (guai, editorial F-9/F-21).
- **`llimpi`** (`commands/llimpi.md` + `skills/llimpi.md`, solo forma plana por
  colisión de nombre) — paso greenfield inti → arki → llimpi → kuraka: prototipo
  con ficha por pantalla + plan `docs/plan/vN/` con un prompt por ciclo y tabla
  de cobertura verificada (editorialcesarvallejo). Ruteo en `arki` y `kuraka-wizard`.
- **`validar-pr`** (skill + `scripts/`, solo Claude) + **`hooks/pr_gate.py`** —
  gate local previo al PR con revisor ciego y catálogo `errores-tipicos` que
  crece; el hook bloquea `gh pr create` sin APROBABLE para HEAD. Inerte salvo
  adopción (`.claude/project/validar-pr/config.sh`). Origen: sie-integraciones +
  azure (idéntico en 4 repos).
- **`agents/pr-writer.md`** generalizado (rama base de config/`origin/HEAD`,
  "Verificación" desde el informe de validar-pr) + `AGENT-HARNESS` + sync arrays.
- **`config-schema`**: `workflow.commit_policy: orchestrator|user`,
  `workflow.base_branch`, `workflow.validar_pr.*` (retrocompatible,
  `schema_version: 1`). La Fase 4 respeta `commit_policy` (azure FD-18, aws).
- **Fase 6.9 — validación del usuario y efectividad** (obligatoria en todo
  modo) + `kuraka-ajuste.py` (0 tokens): cada ajuste que pide el usuario al
  probar se registra textual contra el ciclo EN CURSO (`ajustes/AJUSTES-<REQ>`),
  clasificado (`falto-preguntar` / `falto-hacer` / `bug` / `ux` /
  `cambio-alcance` / `entorno`) y con la fase/agente que debió detectarlo; se
  resuelve con delta + re-corrida del mismo recorrido, por rondas, y el ciclo
  cierra solo con `aceptar` (o `cerrar --motivo`). Al aceptar, la fase 7 corre
  en la misma sesión (el doctor encontró ~100 ciclos abiertos sin RETRO). El
  RETRO gana `## Efectividad`: cada `falto-*` se vuelve un parche a la capa del
  proyecto marcado `harvest-candidate`; `archive_cycles` copia el ledger y
  estampa `aceptacion` / `ajustes_total` / `ajustes_falto` en `meta.yaml`; el
  doctor marca "aceptado, falta solo la fase 7"; el DASHBOARD suma la tabla de
  efectividad y `/kuraka-harvest` agrupa los `falto-*` por `debio` entre
  proyectos y mide la tasa de aceptación en primera ronda por versión.
- **Convivencia con los lineamientos del proyecto** (azure, 2026-11-14) — el
  mount/restore NUNCA sobrescribe un archivo versionado por el proyecto (lo
  lista como "propio del proyecto"); una skill que el proyecto versiona
  (azure `validar-pr`, `security-audit`) se salta entera; ignores en
  `.git/info/exclude` en vez de `.gitignore`; hooks en `settings.local.json` y
  bloque gestionado en `CLAUDE.local.md` cuando los originales están
  versionados. `skills/kuraka.md` §Project guidelines win: usuario > proyecto >
  defaults Kuraka. Causa: GitHub Desktop stasheó en cada cambio de rama el
  `.gitignore` sin commitear y con él todo el estado Kuraka (17 stashes,
  2294 archivos en azure); el ciclo GUAI-3141 quedó sin cerrar e invisible.
- **Backup continuo** — `kuraka-backup.py --state-only` + hook `state_backup.py`
  (SubagentStop/Stop, cada ≤10 min, fail-open): el estado llega al store aunque
  el ciclo no cierre. **`kuraka-doctor`**: `[cycles]` (REQ abierto sin RETRO
  >24 h), `[stash]` (estado Kuraka atrapado en stashes, con comando de
  recuperación), `[gitignore]` (bloque Kuraka sin commitear).
- **`validar-pr` re-basado en la versión de azure** — `validar-push.sh`,
  `instalar-hooks.sh`, baterías `test-validar-pr.sh` / `test-hook-claude.sh`,
  `stack.sh url`, modelo del revisor según el plan Claude montado; `pr_gate.py`
  con semántica azure (falla cerrado en `gh pr`/`push` ilegible) e inerte si el
  proyecto trae su propio validar-pr.
- **`recorrido-e2e`** (skill + plantillas) — la fase 6.8 de todo cambio visible
  ejecuta en un navegador real la tabla `## Recorrido` del plan de pruebas (una
  fila por AC + la frase de resultado): spec Playwright determinista que asevera
  UI **y** efecto en API/BD por paso, con trace/capturas/video, sobre el stack
  aislado de validar-pr; FAIL → historia de fix y se re-corre el MISMO spec; la
  6.5 lo promueve a regresión. `plan-tests` / `po-analyst` emiten la tabla;
  Lite suma L2.5 para cambios visibles.
- **Tests desde la especificación, no desde el código** — el plan de pruebas
  lleva el ORÁCULO de cada caso (entrada → valor esperado + fuente: AC / REQ /
  contrato / regla) y lo marca `ACCEPTANCE` o `INTERNAL`; un valor que la
  especificación no fija es pregunta GATE0. Nueva **fase 3.95**: `test-engineer`
  `TEST_FIRST` escribe los tests de aceptación ROJOS antes de implementar (sin
  leer el código bajo cambio) y los bloquea con **`kuraka-testlock.py`**; la fase
  4 los pone en verde sin poder editarlos (`conflicto de especificación` →
  `unlock` aprobado por el usuario); la fase 6 queda condicional (huecos +
  INTERNAL) y lee el código solo para saber QUÉ falta, nunca QUÉ esperar. Lite:
  el L2 hace TDD en la misma invocación. `code-reviewer`: expectativa sin fuente
  = tautológica; test bloqueado cambiado sin unlock = BLOCKER. Mueve la
  invocación del tester antes del código: mismo número de invocaciones en Normal.
- **Plan de cuenta Claude por mount** — `kuraka-mount.py --plan max|pro|team`
  (también `kuraka mount --plan`, `$KURAKA_CLAUDE_PLAN`, el plan del último mount
  o la pregunta en TTY; default `max`). `MODEL-ROUTING.yaml` gana `claude_plans:`:
  `max` = Fable en gates / Opus en juicio (la columna del vault, copia
  byte-idéntica); `pro` ($20) y `team` (asiento estándar) = techo Sonnet + Haiku
  mecánico (el ruteo con el que corrían guai-agents-platform-azure y sie). Se
  reescribe solo la línea `model:` de los agentes dentro de `render_for_platform`
  y el plan queda en el manifest, así que un mount pro no aparece como overrides.
  La columna `claude` vuelve a fable/opus/sonnet/haiku (se deshace la subida
  sin commitear del 2026-11-04: balanced→opus, fast→sonnet). Tests:
  `tests-vault/test_claude_plans.py`; el test estructural del consumidor lee el plan
  del manifest.
- **Presupuesto por talla S/M/L** (fases 2, 2.5, 3, 4a, 4b, 6) + variantes
  declaradas `1+2+2.5` y `3+probe` (×1.3) en `kuraka-policies` (petsuite 5 retros,
  piscosdalston FD-2).

### Cambiado — agentes
- **Evidencia**: "probar el test" (mutar → rojo → verde) en backend/frontend/
  test-engineer, todo guard con su test de mutación (editorial F-13, guai,
  piscosdalston); techo de turnos del harness (`kuraka-policies` §Tool use
  limits; story-refiner parte historias >~15 archivos / >2 capas — editorial
  F-16, guai FD-15); un runner por host (editorial F-15, 5 retros).
- **`rules/19` R-CONTROL 5–8**: control por la misma cadena de filtros, spy
  negativo con gemelo positivo (kuraka-control FP-9), cardinalidad con universo
  medido (guai FD-2, 6 ciclos), higiene de instrumentos zsh (possuite, sie-int).
  **`rules/21`**: un detector que enumera formas falla cerrado ante una desconocida.
- **Revisores**: BLOCKER nombra el invariante y prueba que no es preexistente;
  historial antes de diferir (diferido ≥2 → se corrige); rutas de error con
  estado previo; ruta de error nueva = superficie de ataque; seguridad por clase
  de amenaza (guai FD-14, petsuite, kuraka-control LL-008). `architect-reviewer`
  E7–E10: `Literal`/enum declarado, modelo de identidad como pregunta bloqueante,
  reusar antes de crear, códigos HTTP desde el mapa de excepciones.
- **Honestidad de verificación**: e2e-tester sin verde por debilitamiento,
  `PASS PARCIAL — n/m`, causas de entorno solo con medición; deployment-verifier
  `NOT VERIFIED` literal; developers paran ante contrato faltante y reportan el
  exit literal del gate (petsuite, guai, sie-integraciones FD-1).
- **Orquestador**: Workflow Status desde `phases_completed` (3.9/6.8/7 no se
  quitan, azure FD-7); Fase 3.9 lee convenciones `applies_to: orchestrator` /
  `environment-traps` y nunca reutiliza la línea base de otro ciclo (azure FD-20, editorial F-31).
- **Telemetría**: prohibido el auto-reporte de tokens/tool uses (`output-schemas`,
  `kuraka-policies`) — subestimaba en 3/10 y 6/7 corridas (azure, possuite, petsuite).

### Store (higiene del harvest)
- 371 `._*` borrados; overrides STALE eliminados (adela, dbcanvas, bol-cert,
  trackingunidades, wacertificado, guai-home, petsuite, piscosdalston, 4 de
  camisassis, sie-int `jira-ticket-sync`, possuite `kuraka`); 7 entradas de
  prueba (`/private/tmp`) borradas; `remediation-20260921-transaction-uow`
  (copia mal nombrada, mismos 85 ciclos) fusionado en `guai-home-marketplace`
  conservando sus 6 RETROs más completos. Respaldos:
  `projects/_harvest-trash-20261114.tar.gz`, `projects/_harvest-merge-guai-originals-20261114.tar.gz`.

### Dejado como tuning (no integrado)
- possuite `hallmark` (licencia por verificar) y `pos-*-auditor`; camisassis
  `vercel-react-best-practices` / `frontend-design`; skills de ops SIE.

### Resultados (harvest 2026-12-01)
- **39 ciclos en 5 proyectos** (36 desde el 14-11): editorial, guai-azure, estimator-v2, possuite, sie-integraciones.
- **Primera es la versión con registro de validación real:** 28 de 39 ciclos con ledger 6.9 (1.1.0: 0 de 172).
  Aceptación en primera ronda **13 de 28 (46 %)**; 6 aceptaciones **delegadas** (5 de ellas en Directo); 11 ciclos
  `sin-registro`. Ajustes por ciclo 0,33; `falto-*` 0,03 (uno solo en toda la versión).
- **Modos:** 13 normal, 8 Directo, 10 reducido, resto variantes. Veredictos: 21 MEDIUM, 5 HIGH, el resto texto libre.
- **Retrabajo medio 2,03** (1.1.0: 0,87) — NO comparable: 1.2.0 lo deriva de la telemetría por hook y 1.1.0 lo
  tipeaba el auditor. Tampoco el costo: los totales del delegado no incluyen al orquestador.
- Lectura: la versión trajo medición donde antes no había (ledger, sesión principal, gates medidos). La señal de
  mejora real todavía no se puede afirmar; la de 1.3.0 se mide por aceptación en primera ronda NO delegada,
  tamaño de ciclo y dispensas usadas en el cierre.

---

## Cambios previos sin publicar, integrados en 1.2.0

Cambios 2026-09-14 — **Ultra Ahorro para Claude Code** (sobre la entrega Codex
del mismo día). El modo mínimo anterior (Lite, 3 invocaciones) no daba ahorro
suficiente, así que la variante Claude se construyó sobre el harness nativo en
lugar de replicar el helper de Codex:

- `skills/kuraka-ahorro.md` pasa a ser el superset Claude del vault: frontmatter
  `model: sonnet` + `effort: medium` + `disallowed-tools: Task`. Cero subagentes
  deja de ser prosa — la herramienta de delegación no está en el pool mientras el
  modo corre. (Los spawns de subagente no pasan por `PreToolUse`, así que el
  "guard de delegación" que proponía el diseño no era implementable como hook.)
- `hooks/orchestrator_guard.py` gana la excepción del modo: escribe bajo las
  raíces de código solo los archivos declarados en
  `.claude/ultra-ahorro/<ciclo>.json`, con el ciclo atado a la `session_id` real
  del payload (`<ciclo>.owner`, O_EXCL) — por archivo y por sesión, nunca un
  allow-file global. Estado no `active`, corrupto, de otra sesión o con rutas
  escapadas no concede nada. El escape `ALLOW-ORCH-WRITE` sigue igual.
- Entradas: `/kuraka-ahorro <tarea>` (la skill ES la entrada) y el corto-circuito
  del paso 0 de `commands/kuraka.md`, que rutea antes de leer los tres documentos
  del pipeline. `kuraka-modes.md` ubica el modo y contrasta explícitamente con
  Lite (Lite conserva revisión independiente; Ultra Ahorro no).
- Montaje por plataforma: `SKILL_PLATFORMS` / `SKILL_ASSET_PLATFORMS` reemplazan
  a `CODEX_ONLY_SKILLS`. Claude recibe la skill pero **no** el helper de Codex;
  Codex recibe ambos; Cursor y Antigravity no reciben el modo. `.claude/` y
  `.codex/ultra-ahorro/` se agregan al `.gitignore` del consumidor.
- Config: `default_mode` acepta `ultra-ahorro` y se agrega el bloque opcional
  `workflow.ultra_ahorro` (enabled + tres umbrales + aviso de contexto) en ambos
  esquemas. Todo opcional; las configs anteriores siguen validando.
- **Bug preexistente corregido**: la proyección Codex de skills (`codex_skill_text`)
  no expandía los marcadores `<!-- kuraka:discipline:… -->`, así que Codex era la
  única plataforma que recibía el marcador crudo en vez de la prosa manual —
  afectaba también a `kuraka-policies`. Ahora expande, como todo render no-Claude.
- Validación: 145 tests del vault (28 nuevos en `tests-vault/test_claude_ultra_ahorro.py`),
  harness del consumidor 26 passed / 7 skipped sobre un fixture montado de verdad,
  `validate-kuraka.sh` sin errores, `kuraka-apply-models.py --check` y
  `kuraka-apply-harness.py --check` sin deriva. **No** se actualizaron proyectos
  consumidores ni se midió ahorro de cuota en sesiones reales: el piloto de la
  propuesta (§11) sigue pendiente y hasta entonces no hay porcentaje que publicar.


Cambios 2026-09-14 — **Ultra Ahorro para Codex**:

- Nueva skill `$kuraka-ahorro`: ejecución directa sin subagentes, scope de bajo
  riesgo, verificación local y cierre breve; no modifica modelos ni permisos.
- `$kuraka` en Codex se convierte en router corto; conserva el flujo delegado en
  `references/workflow.md`. `workflow.codex_default_mode` es opcional y no afecta
  a otros targets. `AGENTS.md` exportado declara la excepción de ejecución directa.
- Helper de ciclo empaquetado con la skill: baseline de archivos, logs de checks,
  detección de scope/validaciones obsoletas, cierre RETRO + telemetría y abort
  sin revertir trabajo. El control de delegación es por instrucciones, no un hook.
- Dashboard distingue consumo desconocido de cero. Montaje/manifest reconocen
  la referencia generada sin falsos overrides; skill exclusiva de Codex.
- Validación: 118 tests del vault, incluido montaje Codex y harness consumidor;
  frontmatter del montaje Claude sin errores/warnings, skill Codex validada,
  sintaxis Python y `kuraka-apply-models.py --check` correctos. No se actualizaron
  proyectos consumidores ni se midió todavía ahorro de cuota en sesiones reales.


Cambios 2026-09-11 — **recalibración de costo del ciclo**. Origen: agregación de
la telemetría del store central (100 ciclos archivados, 1197 runs, 160M tokens).
Motivo: recorte del presupuesto de tokens de Claude del usuario.

Hallazgos que motivan el cambio:
- Mediana por ciclo: **Normal 1.81M (13 runs)** vs **Reduced 601K (6 runs)**.
- **Lite: 0 de 100 ciclos.** Sus criterios v1 (≤3 archivos, ≤50 LOC) eran
  inalcanzables; el modo existía y nadie podía llegar a él.
- La mediana por invocación de subagente es **120–180K sea cual sea la fase**
  (el piso lo pone el arranque del agente, no su trabajo) ⇒ el costo del ciclo
  es `~150K × invocaciones`, no función de la prosa de los agentes.
- Fases 1+2+2.5 por separado: **473K** (123K+171K+179K) vs **123K** combinadas
  (17 ciclos ya lo habían hecho ad-hoc). El split era el default más caro.

### Cambiado
- **`skills/kuraka.md` §Initial decision** — el pipeline se construye HACIA
  ARRIBA desde Lite con disparador nombrado por fase extra; Normal deja de ser
  el default y pasa a ser el techo. Tabla de costo medido por fase opcional +
  obligación de declarar el número de invocaciones previstas como presupuesto.
- **Fases 1+2+2.5 combinadas por defecto** en un solo `po-analyst` (antes solo
  en low-risk). Fase 3 pasa a CONDICIONAL (schema / endpoint nuevo / contrato).
- **`skills/kuraka-modes.md` — Lite v2**: 9 criterios → 7. Los techos de tamaño
  suben (3→8 archivos, 50→200 LOC); las prohibiciones de *superficie* (DB,
  contrato, auth, integraciones) no se mueven — son las que hacen seguras las
  fases omitidas. Objetivo ~450K/ciclo.
- **`agents/po-analyst.md`** — nueva sección `Mode: COMBINED`, que el modo
  invocaba desde 2026-06 sin que el agente lo definiera en ninguna parte.
  Distingue `COMBINED` (tres archivos canónicos) de `LITE_COMBINED` (un
  REQ-LITE embebido) y obliga a escalar en vez de subespecificar.
- **`AGENT-HARNESS.yaml`** — `po-analyst` suma las skills `refine-stories` y
  `plan-tests` y sube a `maxTurns: 80` (hace el trabajo de tres agentes).
- **`skills/kuraka.md` §The mode gate** — el gate de modo deja de ser "apruebas
  el pipeline que propuse" y pasa a ser un MENÚ: análisis de superficie
  determinista (~0 tokens) → 2-3 modos viables vía `AskUserQuestion`, cada uno
  con sus invocaciones, su presupuesto y lo que sacrifica → recomendación en UNA
  línea, por conteo de disparadores (0→Lite, 1→Reducido, ≥2 o ≥4 stories o ≥10
  archivos→Normal). Cuando el cambio es grande se sugiere Normal pero la opción
  barata sigue en el menú con su costo en riesgo; lo único que no se ofrece es un
  modo que rompa los criterios de seguridad de Lite, y aun ese se lista como
  descartado con el criterio que falla. El menú se OMITE si el usuario ya eligió
  modo (en `$ARGUMENTS` o en la conversación previa).
- **`skills/kuraka.md` §The user can FIX the mode** — la escalera de escalado es
  el razonamiento por defecto del orquestador, no una restricción al usuario.
  Escalar se obedece en silencio (sin re-proponer el modo barato ni repetir el
  costo ya mostrado); lo único que se rechaza es bajar a Lite saltándose sus
  criterios de seguridad, y aun eso se dice UNA vez. El modo se puede fijar en
  los argumentos del comando (`/kuraka <req> — modo normal`) o en el gate.
  Nuevo campo de telemetría `mode_selected_by: user | orchestrator`, para que el
  store distinga un modo elegido por el análisis de uno impuesto por el usuario
  (sin él, las mediciones que produjeron esta escalera derivarían sobre sus
  propias recomendaciones). `commands/kuraka.md` lo refleja en el paso 2 y en el
  `argument-hint`.
- **`rules/17`** — T3 promovida a default con las medianas medidas; T11
  corregida (el piso son 60K, el costo esperado es el doble); nueva **T13**
  (el costo del ciclo es `150K × invocaciones`).

Lo que deliberadamente NO se tocó: el tier de modelo de los gates de juicio
(`fable`), la fase 3.9, la 6.8 y la 7 (mediana 47K, la fase más barata de la
suite). Un ciclo mal cerrado cuesta 1.8M de retrabajo — más que todo lo que
ahorraría degradarlos.

Cambios 2026-08-01→05 — paridad de onboarding + cableado de especificaciones al
ciclo. Origen: análisis de contrato productor→consumidor + **primer agent-eval**
(`amauta` ejecutado en sandbox contra `kuraka-control`, 5 spot-checks
confirmados, 14 gaps de definición recolectados). Mecánica reproducible en el
nuevo comando `/kuraka-eval`.

### Añadido
- **`skills/seed-project-conventions.md`** — spec canónica compartida del
  sembrado de `.claude/project/conventions/` + glossary, con modo greenfield
  (`arki`, fuente discovery) y brownfield (`amauta`, fuente código sampleado).
  Brownfield ahora produce la MISMA superficie que greenfield: `api-design`,
  `query-and-repository`, `frontend-branding` (con diff obligatorio de tokens
  diseño↔código y registro de design files aun sin extensión),
  `test-fixtures`, dominio + glossary con relaciones. Registrada en el array
  `SKILLS=()` de `sync-obsidian.sh`.
- **Cableado de especificaciones al ciclo** — `po-analyst`, `story-refiner` y
  `architect-reviewer` (agente + `contexts/*-rules.md` + `analyze-requirement`)
  cargan `docs/arquitectura/domain-model.md`, `flujos/` y las decisiones
  resueltas de discovery cuando existen; reabrir una decisión ✅ o contradecir
  el domain model congelado = BLOCKER. Antes esos docs eran write-only.
- **`amauta` genera `docs/arquitectura/` real** — `domain-model.md` (entidades/
  estados extraídos, split permitido si no cabe en 200 LOC),
  `integrations-overview.md`, `security-model.md`; detecta lessons-learned
  preexistentes (no duplica registro); reporta divergencias perfil↔proyecto
  como señal para harvest; TODO solo en campos de texto libre (enums/workflow
  conservan el default del framework).
- **`kuraka-wizard`** regla C pasa los design files detectados a `amauta`.
- **`commands/kuraka-eval.md`** — el eval-loop reproducible (symlink en
  `.claude/commands/`, en `EXPORT_SKIP`): cruza `projects/*/overrides/` como
  señal de priorización/corroboración, ejecuta en sandbox, verifica claims,
  y **persiste cada corrida en `evals/runs/`** comparando contra el baseline
  anterior (CERRADO/REAPARECIDO/PERSISTENTE/NUEVO → MEJORÓ/IGUAL/EMPEORÓ).
  Baseline inicial registrado: `EVAL-amauta-kuraka-control-20260801.md`
  (12 fixes aplicados, 2 gaps abiertos, 1 falsa alarma).

### Corregido
- **`config-schema.{yaml,json}`** (retrocompatible, sigue `schema_version: 1`):
  `null_syntax` amplia el enum a TS/Rust (`T | null` ya existía en dbcanvas y
  NO validaba); `enums_for_states` acepta política
  `always|own-vocabulary-only|never` (booleans = alias legacy);
  `tenant_column_name` admite vacío/null cuando `multi_tenant: false` (la
  config real de kuraka-control no validaba); nuevos opcionales
  `paths.extra_tests_roots` (monorepo/co-located) y `paths.shared_roots`
  (seam de contratos; cambios ahí = cambio de contrato).

### Corregido — Ola 0 de integración Claude Code (2026-08-22)

Origen: auditoría `INFORME-AGENTES-CLAUDE-CODE-2026-08.md` + `ROADMAP-CLAUDE-10.md`.

- **`model: fable` verificado empíricamente** — un subagente lanzado con el alias
  `fable` corrió sobre `claude-fable-5` (evidencia: system prompt del run,
  2026-08-22). El tier frontier de `MODEL-ROUTING.yaml` queda confirmado.
  Residual: confirmar una vez en sesión de consumidor que un agente registrado
  por frontmatter resuelve igual.
- **`kuraka-policies.md` §Model Routing** — tabla obsoleta (pre-Fable, con
  instrucción de editar frontmatter a mano) sustituida por referencia a
  `MODEL-ROUTING.yaml` + `kuraka-apply-models.py` como única vía.
- **`kuraka-policies.md` §Timeout** — eliminado el timeout fijo de 10 min, que
  contradecía el protocolo de liveness (REQ-20260801: agente sano de 7 h). La
  salud se juzga solo por liveness (polls de archivos), nunca por duración.
- **Conteos unificados** — `commands/kuraka.md` decía "11-phase" (kuraka.md
  define 8 + subfases); CLAUDE.md decía 16 subagentes (hay 23: 13 pipeline +
  3 entrada + 7 on-demand).
- **`skills/kuraka.md`** — nueva sección "On-demand agents (outside the phase
  map)": tabla de invocación de los 7 agentes ayllu con su trigger y qué fase
  NO sustituyen. Antes no existía criterio central de invocación.
- **`agents/contexts/README.md`** — regenerado: separa reglas de framework
  (16–19, siempre presentes) de reglas de proyecto (01–15, solo sie_v2 — con
  instrucción de `ls` antes de mapear, para no buscar archivos inexistentes en
  otros consumidores). Estaba fechado 2026-04-17.
- **Descriptions de 10 agentes recortadas a estilo trigger** (provider-contract-
  validator 834→~250 chars, sentry-resolver, deploy-diagnostician, inti,
  pentest-auditor, checkmarx-remediation, arki, migration-deployability,
  amauta, jira-ticket-sync): la description es el criterio de enrutamiento que
  Claude Code carga en TODA sesión del consumidor (~2K tokens fijos, −60 %);
  el detalle (política read-only, entregables, codename quechua) sigue en el
  body de cada agente. De paso se retiró la mención hardcodeada a
  `guai-platform-backend` en sentry-resolver (project-specific en agente de
  framework).

### Añadido — Ola 1 de integración Claude (capacidades gobernadas, 2026-08-22)

Origen: `ROADMAP-CLAUDE-10.md` Ola 1 (dimensiones D3 least-privilege + D9
aislamiento multi-plataforma). Regla de convivencia: **el vault es el superset
nativo de Claude; las plataformas no-Claude SUSTRAEN en el render** — Antigravity/
Codex/Cursor no reciben ninguna clave que no entiendan, y el render Claude sigue
siendo copia byte-idéntica del vault (requisito del subsistema de overrides).

- **`AGENT-HARNESS.yaml` + `kuraka-apply-harness.py`** — fuente única de las
  capacidades de harness Claude por agente (`tools` / `disallowedTools` /
  `maxTurns`; `skills` y `memory` declarados pero con emisión apagada hasta las
  Olas 3/4). Mismo patrón de gobernanza que MODEL-ROUTING: nunca editar esas
  claves a mano; `--check` reporta drift (exit 1). Aplicado a los 23 agentes:
  revisores puros (`code-reviewer`, `security-reviewer`, `migration-reviewer`,
  `migration-deployability`) con `disallowedTools: Write, Edit, NotebookEdit`
  (aislamiento de rol por harness, no por prosa); `deployment-verifier` con
  allowlist `Read, Grep, Glob, Bash`; `maxTurns` como tope duro anti-runaway a
  ~2× del cap blando de policies (el cap blando 1× sigue siendo del orquestador).
- **`kuraka_common.strip_claude_frontmatter` + `CLAUDE_ONLY_FRONTMATTER_KEYS`** —
  sustracción de claves Claude-only en `copy_file` para todo target ≠ claude
  (Antigravity y Codex conservan intactas sus reescrituras de rutas; Cursor, que
  copiaba verbatim, ahora también sustrae). Verificado no-op sobre los 87
  archivos previos del vault.
- **`tests-vault/test_claude_integration.py`** (vault-only, no se monta): 11
  tests que fijan el contrato — render claude verbatim, renders no-Claude sin
  fugas de claves y con sus proyecciones de rutas intactas, biyección y no-drift
  mapa↔agentes, revisores write-denied.
- **`validate-kuraka.sh`** — self-checks del vault: corre ambos `--check`
  (models + harness) antes de validar el mount del consumidor.

### Corregido — Ola 1 (2026-08-22)

- **`kuraka-modes.md` L3 (Lite)** — el `code-reviewer` ya no "escribe tests si
  faltan": lista los tests faltantes como findings y el orquestador enruta un
  micro-pase al agente L2. Coherente con su denegación de Write/Edit y con el
  aislamiento de rol (un revisor que escribe los tests que luego aprueba se
  auto-audita). El RETRO corto de L3 se devuelve como contenido del informe y lo
  persiste el orquestador.

### Añadido — Ola 2 de integración Claude (hooks + adelgazamiento de prosa, 2026-08-22)

Origen: `ROADMAP-CLAUDE-10.md` Ola 2 (D2 enforcement por harness + D4 telemetría
determinista). Los cuatro fallos de disciplina más documentados del framework
pasan de prosa-que-el-modelo-debe-obedecer a enforcement determinista a 0 tokens.

- **`hooks/` (Claude-only)** — 4 hooks Python autocontenidos, fail-open, inertes
  fuera de un proyecto Kuraka (requieren `kuraka.config.yaml`):
  `telemetry_append.py` (PostToolUse/Task → apende cada run a
  `agent-telemetry/HOOK-LOG.jsonl`; la completitud deja de depender de la
  memoria del orquestador — regresión de 3 ciclos, 12/31 runs perdidos),
  `gate_integrity.py` (PreToolUse/Bash → bloquea pipes sobre
  `test_cmd`/`lint_cmd`/`typecheck_cmd`; el falso verde T7 se vuelve imposible;
  escape aprobado: `KURAKA_GATE_PIPE_OK`), `orchestrator_guard.py`
  (PreToolUse/Write|Edit → la sesión principal no escribe bajo los code roots;
  excepción one-shot `touch .claude/hooks/ALLOW-ORCH-WRITE`), y
  `output_validate.py` (SubagentStop → contrato universal Confidence/Verdict,
  con guarda anti-bucle; reemplaza la relectura terminal de las 207 líneas de
  `output-schemas.md` por agente y por fase).
- **Cableado**: `kuraka-mount.py` monta `hooks/` SOLO para el target claude y
  hace merge no destructivo e idempotente de `hooks/settings-hooks.json` en el
  `.claude/settings.json` del consumidor (entradas kuraka reemplazadas, hooks
  del usuario preservados, settings corrupto nunca se pisa).
- **Bloques discipline (`discipline/`)**: donde un hook reemplaza prosa, el
  vault deja nota-slim + marcador `<!-- kuraka:discipline:<n> -->`; los renders
  no-Claude re-expanden el marcador a la prosa manual completa
  (`_expand_discipline`) — Antigravity/Cursor/Codex no pierden ninguna regla.
  Aplicado en: `kuraka.md` §Orchestrator constraint (protocolo de violación),
  `kuraka-policies.md` §Gate integrity y §Token Telemetry (el orquestador ahora
  ENRIQUECE y concilia contra HOOK-LOG.jsonl en Fase 7), sección Output
  Validation de los 13 agentes de pipeline (+ reglas inline de code-reviewer y
  migration-reviewer), y nota de plataforma en `skills/verify-output.md`.
- **Tests**: `tests-vault/test_hooks.py` — 11 tests nuevos (22 totales en
  verde): hooks ejercitados como subprocesos reales (bloqueos, escapes one-shot,
  guarda anti-bucle, parseo de usage), expansión discipline solo-no-Claude, y
  merge de settings preservando hooks del usuario.

### Añadido — Ola 3 de integración Claude (skills nativas + regla siempre-activa, 2026-08-22)

Origen: `ROADMAP-CLAUDE-10.md` Ola 3 (D1 formato nativo de skills + D5). Claude
Code solo registra skills como directorios `skills/<n>/SKILL.md`; los `.md`
planos que montábamos NO se registraban (funcionaban solo como lecturas por ruta).

- **`sync_claude_skills()`** en el mount (target claude): cada `skills/<n>.md`
  del vault aterriza como `.claude/skills/<n>/SKILL.md` (forma registrada) Y
  como el flat `.claude/skills/<n>.md` (compat de transición — las referencias
  por ruta de los agentes siguen resolviendo; el flat se retira una versión de
  suite después de migrar las referencias). Ambas copias byte-idénticas al vault.
- **Overrides**: `_skill_dir_canonical` canonicaliza `skills/<n>/SKILL.md` al
  baseline `skills/<n>.md` (sin esto, cada SKILL.md era un override fantasma);
  un SKILL.md editado se detecta como override real; `restore_overrides` ahora
  espeja SKILL.md → flat (`_mirror_claude_skill_copies`, SKILL.md manda).
- **Clasificación de invocabilidad** (frontmatter del vault, sustraído para
  no-Claude — `disable-model-invocation`/`user-invocable`/`context` añadidos a
  `CLAUDE_ONLY_FRONTMATTER_KEYS`): 19 skills internas de fase + verify-output y
  el núcleo kuraka/kuraka-modes/kuraka-policies = no invocables ni auto-invocables
  (evita colisión de `/kuraka` skill-vs-command y limpia el menú `/`);
  compact-context/detect-patterns/gap-analysis = `context: fork` (contexto
  limpio); facilitate-discovery/diagnose-deploy/seed-project-conventions siguen
  invocables.
- **Precarga `skills:` activada** (`emit.skills: true` en AGENT-HARNESS):
  14 agentes precargan sus skills de fase — se elimina el paso "lee tu skill".
- **Regla 19 siempre activa**: `ensure_claude_md_block` — el mount escribe un
  bloque gestionado (`<!-- kuraka:managed:begin/end -->`) en el CLAUDE.md del
  consumidor con `@.claude/rules/19-evidence.md`; idempotente, contenido del
  usuario intacto. Retirado el `alwaysApply: true` (Cursor-ism inerte) de las
  reglas 17/19.
- **Tests**: +7 vault-only (29 en verde) — doble copia byte-idéntica, no-fantasma
  y detección de override en SKILL.md, espejo en restore, strip de claves de
  skill para no-Claude, bloque CLAUDE.md idempotente. El harness estructural
  montado (`tests/kuraka/test_structure.py`) gana 3 checks: SKILL.md por skill,
  no-colisión del núcleo kuraka con slash commands, y revisores write-denied.

**Residuales de transición** (retirar el flat en la próxima versión de suite):
migrar las referencias `.claude/skills/<n>.md` de agentes/commands a
`<n>/SKILL.md`, y actualizar `sync-obsidian.sh` al layout de directorios (hoy
sigue funcionando gracias a las copias flat). Las claves informativas `agent:`/
`phase:` en frontmatter de skills se conservan (Claude las ignora).

### Añadido — Ola 4 de integración Claude (memoria, supervisión, higiene de prompts, 2026-08-22)

Origen: `ROADMAP-CLAUDE-10.md` Ola 4 (D6/D7/D8). Cierre del roadmap ejecutable
en vault; re-medición del scorecard: ~3,2 → **~9,1** (décimas restantes = gates
de campo en el próximo ciclo real).

- **`memory: project` activo** (`emit.memory: true`): `final-auditor` mantiene
  su **patch-ledger** en memoria de agente (pendientes + contadores de OPEN
  FRAMEWORK DEBT; el Prior-Retro Check parte de conciliar el ledger, no de
  releer el RETRO anterior); `pattern-detector` mantiene un **pattern-index**
  incremental con watermark (procesa solo retros nuevos). Fallback manual
  documentado para plataformas sin memoria.
- **`hooks/liveness_watch.sh`**: watcher streaming de mtimes sobre las rutas
  autorizadas del implementador (Monitor / Bash background) — reemplaza el
  polling manual; la política de liveness queda como REGLA DE DECISIÓN y
  recomienda lanzar implementadores L como subagente background. Decisión:
  `background:` NO se fija en frontmatter (elección por-story del orquestador).
- **Digest protocol en 13/13 agentes de pipeline**: si el prompt trae
  `## Context digest`, los pasos de carga config/stack-profile se consideran
  ejecutados — cierra el conflicto "carga tu contexto" vs T1 "no releas"
  (fases 2/2.5/3 corrían 1,9× re-derivando).
- **`agents/contexts/EVIDENCE.md`**: registro por incidente (18 entradas:
  DD-1031, REQ-20260611/0703/0801/0804, LL-009/014/016/017/020, S5c, guai,
  clinica-dental, facturacion, adela/dbcanvas/sie-v2…) — los prompts citan por
  ID; la narrativa vive aquí. Convención de compactación: archivo tocado =
  narrativa movida.
- **`e2e-tester` 282→209 líneas** (−26% sobre haiku): playbook CRUD completo
  movido a `contexts/e2e-tester-rules.md` (el agente conserva el puntero
  obligatorio); reglas 8–14 comprimidas a su núcleo accionable con provenance.
- **`hooks/review_mechanics.sh`**: los greps deterministas de los revisores
  (secretos, console.log/print, tokens de diseño, double-submit, namespace
  type-imports, imports-en-funciones) corren como script del orquestador a ~0
  tokens; `code-reviewer`/`security-reviewer` ADJUDICAN el resultado del digest
  (falso positivo vs finding + severidad) en vez de ejecutar greps con un
  modelo frontier. Grep POSIX (`[[:space:]]`) — compatible macOS/Linux.
- **Tests**: +6 vault-only (35 en verde), incluido smoke real de
  review_mechanics con plantas de secreto/console.log detectadas.

### Añadido — `kuraka-mount.py --update` (framework-only refresh, 2026-08-22)

- **Modo `--update` / `-u` / `update`** en el mount: actualiza SOLO la capa de
  framework (agents con capacidades de harness, skills `SKILL.md` + flat,
  commands, rules, hooks + merge en settings.json, bloque CLAUDE.md, contexts,
  stack-profiles, templates, tests/kuraka), re-aplica overrides, y por diseño
  NO toca historial ni contenido del proyecto: `docs/process/**` (REQ, retros,
  checkpoints, telemetría, lessons-learned), `.claude/project/`,
  `kuraka.config.yaml`, ni el registro del vault (sale antes de auto-register/
  restore/seed/adopción). No interactivo. Superficies: `mount-kuraka --update`,
  alias `kuraka-update` (dotfiles) y el comando `/kuraka-update` reescrito para
  usarlo.
- **Fix de clobber latente en el mount completo**: los seeds de
  `docs/process/lessons-learned.md` y `agent-telemetry/DASHBOARD.md` se
  copiaban SIN guarda en cada re-mount (`copy_file` no compara mtimes),
  pisando el contenido acumulado del proyecto con la plantilla del vault.
  Ahora son seed **solo-si-falta** en todos los modos.
- **Consciente de plataforma** (corrección sobre la primera versión del modo,
  mismo día): `--update` sin `--target` **auto-detecta** la(s) plataforma(s) ya
  montadas en el proyecto (`.claude`/`.agents`/`.codex`/`.cursor` con `agents/`)
  y refresca CADA una con su propio render — el riesgo de plantar material
  solo-Claude en un proyecto Antigravity/Codex/Cursor (o al revés) queda
  cerrado. Con `--target` explícito, verifica que esa plataforma esté montada y
  se NIEGA a estrenarla (eso es del mount completo). Proyecto multi-plataforma →
  fan-out secuencial por plataforma. `/kuraka-update` (comando) detecta la raíz
  por cualquier plataforma, no solo `.claude`.
- **Tests e2e** (`tests-vault/test_update_mode.py`, 39 en verde): historial
  byte-idéntico + framework esencial en claude; detección antigravity con
  render limpio (sin claves Claude-only, sin hooks, sin `.claude/agents`);
  rechazo de plataforma no montada y de proyecto sin montar; fan-out dual
  claude+antigravity con el render correcto en cada lado; cero efectos en el
  registry.

### Corregido — `/kuraka` quedaba inaccesible tras `kuraka-update` (2026-08-22)

- **Síntoma**: después de un `kuraka-update`, invocar `/kuraka` en el proyecto
  respondía *"This skill can only be invoked by Claude, not directly by users"*.
- **Causa**: la Ola 3 empezó a montar la forma registrada
  `.claude/skills/<n>/SKILL.md`. El nombre `kuraka` existe a la vez como skill
  (núcleo del orquestador, `user-invocable: false` a propósito) y como comando
  de entrada (`commands/kuraka.md`). Una skill registrada **eclipsa** al comando
  del mismo nombre, así que `/kuraka` resolvía a la skill no invocable en vez de
  al comando. Solo se manifestaba en proyectos ya actualizados a la Ola 3
  (antes existía únicamente la copia plana, que Claude Code no registra).
- **Fix** en `kuraka-mount.py::sync_claude_skills` (aplica a mount completo y a
  `--update`): una skill cuyo nombre coincide con un `commands/*.md` se monta
  SOLO como copia plana `.claude/skills/<n>.md` — que es como la leen el comando
  y el orquestador — y cualquier `<n>/SKILL.md` previamente montado se **borra**
  (limpia los proyectos ya afectados en su próximo update, sin pasos manuales).
- **Tests**: +3 vault-only (42 en verde): no-registro del nombre en colisión,
  limpieza del `SKILL.md` obsoleto, y guarda inversa que falla si aparece una
  colisión skill↔comando nueva en el vault.
- Proyecto afectado y ya corregido: `PetSuite`.


### Añadido — `kuraka-map.py` (capa de datos del tablero kuraka-control, 2026-08-22)

- **`kuraka-map.py`** — emite el grafo de cableado vivo de la suite como JSON,
  parseando SOLO archivos reales: frontmatter de `agents/*.md` (model, maxTurns,
  tools/disallowedTools, skills, memory) + los marcadores que los agentes ya
  declaran en su cuerpo (`**Phase**`, `**Receives from**`, `**Delivers to**`,
  `**Trigger**` — las referencias con backticks se vuelven aristas),
  `skills/*.md` (invocabilidad/fork), `hooks/`, `commands/` y `rules/16-19`.
  Editar un .md y regenerar recablea el grafo — cero curación manual.
  Modos: stdout, `--out`, y `--inject <html>` (reemplaza el marcador
  `/*__KURAKA_DATA_END__*/` del prototipo de tablero de nodos). Es la capa de
  datos de la feature kuraka-control: el prototipo embebe un snapshot; la
  versión viva lo serviría/consumiría directo.
- **`ROADMAP-AYLLU-MAP.md`** — plan para llevar el prototipo del tablero de
  nodos a kuraka-control como ciclos `/kuraka` (entrada pre-flow, no
  implementación desde el vault). Encaje analizado contra el estado real de ese
  proyecto: la vista **es la story S9** ya reservada en su build order, y la
  capa viva es **S8**. Hallazgo clave: `HOOK-LOG.jsonl` (hook `telemetry_append`
  de la Ola 2) es la **fuente de eventos que `adr-004-live-state-watcher`
  declaraba inexistente** — desbloquea ese spike. Deudas detectadas en
  kuraka-control: `AgentKey` con 16 de 23 agentes, 16 tokens `--ag-*`, y
  `kuraka.lock` en 0.3.4 (precondición: correr `kuraka-update` allí).

### Corregido — gates de campo de las Olas 0–4 (validación en kuraka-control, 2026-08-23)

Primera verificación **en un consumidor real** de todo lo montado por las Olas
0–4. Resultado: los 4 gates de campo que quedaban pendientes en el roadmap
pasan, y el ejercicio encontró un bug propio.

- **BUG PROPIO CORREGIDO** — `kuraka-artifacts/tests/kuraka/test_structure.py`:
  el check `test_should_register_every_skill_as_skill_md_dir` (añadido en la
  Ola 3) **contradecía la regla de colisión skill↔command** añadida después:
  exigía `SKILL.md` para TODA skill, incluida `kuraka`, que se monta flat-only
  a propósito (una skill registrada ensombrece al comando homónimo). El arnés
  fallaba en cualquier proyecto montado. Ahora exime a las skills que colisionan
  con un comando y se añade el guard inverso
  (`test_should_not_register_a_skill_that_shadows_a_command`). Verificado en
  kuraka-control: **26 pasan, 0 fallan**.
- **Gates de campo verificados** contra kuraka-control (mount del 2026-08-23,
  manifest `suite_version: 1.1.0`, 85 baselines, 23 agentes, 28 skills en
  formato SKILL.md, 4 hooks + 2 scripts cableados en `.claude/settings.json`):
  `validate-kuraka.sh` 0 errores/0 warnings; `gate_integrity` bloquea
  (exit 2) `npm -w backend run test | tail` y deja pasar el comando sin pipe;
  `orchestrator_guard` bloquea la escritura del orquestador en `backend/`
  (exit 2), deja pasar la del subagente y la de `docs/`.
- **Deuda detectada (no corregida aquí)**: el modo `--update` **no actualiza
  `kuraka.lock`** — kuraka-control quedó con `kuraka_version: 0.3.4` /
  `mounted_at: 2026-06-07` mientras su manifest ya dice 1.1.0. Es el dato que
  la story S2 de ese proyecto usará para el indicador de drift. Queda como
  pregunta abierta del ciclo S9 (ver su `docs/process/INPUT-S9-ayllu-map.md`).

### Corregido — Subsistema de overrides / backup central (2026-08-29)

Auditoría del store central (`projects/`) tras validar `kuraka-backup`. Dos
defectos con efecto directo sobre proyectos reales:

- **La línea base del mount manifest era el hash del vault, no el del render.**
  En Antigravity/Cursor/Codex el mount ESCRIBE un render (frontmatter Claude
  restado, discipline re-expandida, rutas proyectadas), así que ningún archivo
  montado coincidía nunca con su baseline: **la suite entera se clasificaba
  como “tuning del proyecto”** (petsuite `.agents` 104, camisassis 153,
  `.codex` 52), se respaldaba y se re-aplicaba en cada mount, y el proyecto
  quedaba **congelado** en una versión vieja del framework (el `amauta` de
  petsuite seguía en la descripción anterior a `239262a`, 2026-08-23, con
  manifest del mismo día). Ahora el render vive en
  `kuraka_common.render_for_platform` / `render_vault_content` — la MISMA
  función que usa `kuraka-mount.copy_file` — y `write_mount_manifest` hashea su
  salida. `detect_overrides` además reconoce el render actual del vault (sirve
  para mounts legacy sin manifest) y el fallback de historia git ahora renderiza
  cada versión histórica para la plataforma. Efecto medido: petsuite `.agents`
  104 → 4, camisassis 153 → 65 (los 65 son skills de terceros reales),
  `.codex` 52 → 0, chattubd/clinica/guai/kuraka-control/petsuite/simuladorcostos
  (claude) → 0. Mount limpio de las tres plataformas: **0 overrides**.
- **El store de overrides era plano y la plataforma se autodetectaba.**
  Un proyecto montado para varias plataformas a la vez (PetSuite tiene
  `.claude/` y `.agents/`) tenía un único `overrides/`: el último snapshot
  ganaba y un restore podía pegar el render de Antigravity dentro del mount de
  Claude (frontmatter de arnés perdido, rutas reescritas). El pre-flight de
  `kuraka-mount` además llamaba a `kuraka-backup --overrides-only` **sin
  `--target`**. Ahora el store es `overrides/<plataforma>/<cat>/…` (con
  migración automática del layout plano, leyendo la plataforma del `MANIFEST.md`
  viejo), `restore_overrides` lee sólo su plataforma, y la resolución de
  plataforma es explícita (`kuraka_common.detect_platform`: `--platform` >
  `--target` > `$KURAKA_TARGET` > manifest más reciente > `.claude`).

Otros ajustes del mismo pase:

- `_skill_dir_canonical` ya no fuerza `skills/<n>/SKILL.md` → `skills/<n>.md`:
  el vault tiene ambas formas y las skills sólo-directorio (`sentry-triage`,
  `sync-codex-parity`) se leían como archivos custom en 5 proyectos.
- Artefactos del mount de Codex que no son copias (skill nativa reconstruida por
  `sync_codex_skills`, comando publicado como skill por `kuraka-export`, bloque
  `kuraka-codex-entrypoint`) ya no cuentan como override.
- `copy_file` y la proyección de skills Codex escriben con `newline="\n"`, para
  que la línea base valga también en Windows.
- `backup.yaml` gana `last_overrides`: un `--overrides-only` (pre-flight del
  mount) ya no finge un backup completo, pero deja constancia. El pre-flight
  sólo toca el sidecar de proyectos **registrados** (antes dejaba rastro en
  `projects/` al montar un target desechable).
- Tests: `tests-vault/test_overrides_store.py` (11 casos) cubre línea base
  renderizada, mount limpio sin overrides, tuning real sí detectado, store por
  plataforma, migración del layout legacy y resolución de plataforma.

### Corregido — Identidad de proyecto en el store central (2026-08-30)

El store se indexa por slug (`kuraka.config.yaml project.name`, si no el nombre de
la carpeta), así que **renombrar una solución partía su historia en dos entradas**.
Había tres pares apuntando al mismo directorio: `plugginsqlagent`+`dbcanvas`,
`facturacion`+`facturacion-honorarios` y `parplus`+`parplus-src-package-json-2-
appparplus-slugified`.

- **`kuraka-merge-project.py`** (nuevo) — fusiona dos entradas del store:
  une `layer/`, `state/`, `cycles/` y `overrides/<plataforma>/` sin pisar el
  destino (conflicto = gana el destino y se reporta; `--prefer-source` invierte),
  funde `backup.yaml` (unión de ramas, la fecha más reciente de cada campo),
  re-apunta las filas de `INDEX.md`, deja el nombre viejo como `aliases:` +
  “Historial de nombres” en el registry, y borra la entrada origen al final.
  `--dry-run` por defecto en la recomendación; avisa si los dos registros apuntan
  a rutas distintas (no sería un rename).
- **`project_slug` endurecido** — el escaneo tomaba cualquier `name:` indentado
  bajo `project:`, así que una línea dentro de un `description: |` generó el slug
  `parplus-src-package-json-2-appparplus-slugified`. Ahora sólo acepta un hijo
  directo de `project:` (≤ 4 espacios) y valida que el valor parezca un nombre
  (`_plausible_project_name`: sin `/`, sin `:`, ≤ 3 espacios, slug ≤ 40 chars);
  si no, cae al nombre de la carpeta.
- **`kuraka-discover.py`** — reporta `store PARTIDO en N slugs` con el comando de
  fusión listo para copiar, y reconoce mounts de CUALQUIER plataforma
  (`.agents/`, `.codex/`, `.cursor/`): camisassis, montado sólo para Antigravity,
  figuraba como “registrado pero NO montado”.
- Tests: `tests-vault/test_store_identity.py` (10 casos) — derivación de slug,
  el bloque plegado que ya no puede secuestrarlo, detección de duplicados, marcador
  multi-plataforma, y las tres garantías del merge (fusiona, no pisa, dry-run).

### Corregido — Adopción automática y deriva de slug (2026-08-31)

Reportado desde guai-home-marketplace: proyectos sin `kuraka.config.yaml` y con
retros/telemetría mal mapeados. Causa raíz: **el mount nunca creaba los artefactos
de adopción**, solo imprimía cómo crearlos. `kuraka-init.py` sí los genera, pero es
el entry point “recomendado”, no el que se usa a diario — el flujo documentado de
cambio de rama es `mount-kuraka`. Resultado: 5 de 15 proyectos montados corrían sin
config (guai, sie-integraciones, simuladorcostos, chattubd, sisgovari), y sin
`docs_process_root` declarado los agentes improvisaron la ruta de salida: guai
terminó con sus retros repartidos entre `docs/process/retros/` (41) y
`docs/process/agent-retrospectives/` (59), 36 de ellos duplicados. Los proyectos
CON config tienen los retros en un solo directorio — la correlación es 1:1.

- **`kuraka-init.py --adopt`** (nuevo) — dibuja solo los artefactos de adopción que
  falten: el DRAFT de `kuraka.config.yaml` (desde `kuraka-inspect`, con TODOs) y el
  esqueleto del layer. No pisa nada, no monta, no registra. `--layer-root` lo hace
  consciente de la plataforma (`.agents/project`, `.codex/project`), igual que
  `write_project_skeleton` / `project_layer_populated`, que estaban clavados en
  `.claude/project`.
- **`kuraka-mount.py`** lo invoca cuando falta el config o el layer. Un mount limpio
  ya no imprime “ADOPCIÓN INCOMPLETA”; un segundo mount es no-op.
- **Guard de deriva de slug** (`kuraka_common.registered_slug_for_path`) — el store
  se indexa por `project.name` del config, así que editar ese nombre arrancaba un
  SEGUNDO store para el mismo directorio y dejaba la historia varada en el viejo.
  El config de guai (escrito por `amauta`) decía `guaihome-marketplace` mientras su
  store —1081 archivos, 62 ciclos— vive en `guai-home-marketplace`: el siguiente
  backup lo habría partido. Ahora `kuraka-backup` y el upsert del registry conservan
  el slug REGISTRADO, avisan por stderr y sugieren `kuraka-merge-project.py` para
  oficializar un rename. `--name` sigue mandando por encima.
- Tests: 5 casos nuevos en `tests-vault/test_store_identity.py` (draft de config +
  esqueleto, idempotencia, layer-root por plataforma, el guard, y el override
  explícito con `--name`).

### Corregido — Telemetría rezagada y join por REQ corto (2026-08-31)

Detectado al pasar `--update` + backup por los 15 proyectos montados y auditar el
resultado archivo por archivo (no por código de salida):

- **Un ciclo ya archivado se saltaba entero**, y la telemetría se escribe DESPUÉS
  del RETRO (el final-auditor cierra el ciclo, el dashboard agrega más tarde): el
  ciclo archivado sin telemetría se quedaba así para siempre salvo `--force`.
  `archive_cycles` ahora adjunta la telemetría rezagada y corrige `has_telemetry`
  en el `meta.yaml` (`_attach_late_telemetry`).
- **El join era el nombre exacto de archivo**, pero los proyectos nombran la
  telemetría con el REQ corto y el RETRO con el slug completo
  (`REQ-20260813-REQ-011-telemetry.json` ↔
  `RETRO-REQ-20260813-REQ-011-slot-duration-overlap-prevention.md`): 7 de los 14
  archivos de telemetría de petsuite nunca llegaban al store. `_find_telemetry`
  hace un match relajado por prefijo, sólo si el prefijo corta en un `-` del REQ,
  mide ≥ 12 caracteres y hay **exactamente un** candidato — nunca adivina.
  Cobertura de telemetría en el store: petsuite 2/56 → 9/56, total 189 ciclos con
  102 telemetrías adjuntas.
- **Y el sufijo tampoco era obligatorio en la práctica**: adela escribe
  `docs/process/agent-telemetry/<REQ>.json`, sin `-telemetry`. Dentro de ese
  directorio un `.json` ES telemetría, por ubicación, así que ahora también se
  acepta esa forma (`_telemetry_stem`); `DASHBOARD.md` queda fuera por extensión.
- Tests: `tests-vault/test_cycle_archive.py` (8 casos) — adjunte exacto, adjunte
  rezagado sin `--force`, match por REQ corto, nombre sin sufijo, y las cuatro
  negativas (prefijo ambiguo, prefijo que no corta en frontera, stem demasiado
  corto, dashboard).

Pasada operativa del mismo día: `kuraka-mount --update` + backup completo en los 15
proyectos montados (17 plataformas). Chequeo posterior de config, layer, manifest de
mount, coherencia overrides-vivos↔store, RETROs archivados, telemetría y state:
**cero hallazgos abiertos** (el nombre de guai en su config se alineó a
`guai-home-marketplace`, el slug con el que vive su store de 62 ciclos).

Cobertura de telemetría tras los arreglos: **103 de 189 ciclos**. Los 86 restantes
NO son un fallo de mapeo — son ciclos que nunca la escribieron. Dos causas, ambas
del lado del proyecto: los 16 ciclos de camisassis son del 10–12 de agosto,
anteriores al bloque `discipline/telemetry.md` (23 de agosto) que da la instrucción
manual a las plataformas sin hooks; y en general las plataformas no-Claude no tienen
el `PostToolUse` que en Claude escribe la entrada sola. Verificado que la prosa
manual SÍ llega expandida al mount de Antigravity de camisassis (y que no queda
ningún marcador `kuraka:discipline:` sin expandir).

### Añadido — `kuraka-doctor`: la verificación deja de ser manual (2026-08-31)

Cierre de los tres pases de arreglos anteriores. Todos los defectos que se
corrigieron a mano eran **silenciosos**: el mount salía 0, el backup salía 0, y el
store igual estaba mal. Un código de salida no es evidencia, así que la
verificación que se hizo a mano ahora es una herramienta cableada al ciclo de vida.

- **`kuraka-doctor.py`** (nuevo) — chequea el RESULTADO, por proyecto o `--all`:
  registro en el store, `kuraka.config.yaml` presente y con `project.name` de
  acuerdo con el slug que el store ya usa, layer de especialización, mount
  manifest por plataforma estampado con la suite vigente, ajustes locales de
  agentes en sincronía con el store, RETROs archivados, telemetría adjunta y
  `docs/process` espejado. Exit 0 sano · 1 hallazgos.
  `--fix` aplica solo lo seguro (redactar config/layer, registrar, re-sincronizar
  overrides, backup completo) y vuelve a diagnosticar. Dos cosas NO se arreglan
  solas, a propósito: un manifest ausente pide `--update` (regenerarlo desde los
  archivos actuales congelaría un ajuste real del proyecto como línea base), y un
  desajuste de slug es una decisión de nomenclatura, nunca una reescritura
  automática.
- **Cableado al ciclo de vida**, para que nadie tenga que acordarse:
  `SessionStart` (hook `session_doctor.py`, solo Claude: calla si está sano, nunca
  bloquea), preflight de `skills/kuraka.md` §Prerequisites, gate de la Fase 7
  (ahora exige RETRO + backup en 0 + **doctor verde**, en `kuraka.md` y en el paso
  10 nuevo de `run-audit.md`), y la cola de cada `kuraka-mount.py`.
  Comando `/kuraka-doctor` para las corridas a mano.
- `repair()` invoca los scripts hermanos por `__file__`, no por `--vault`: el
  vault dice qué store y qué baseline usar, no dónde viven las herramientas.
- Tests: `tests-vault/test_doctor.py` (10 casos) — proyecto sano en verde, cada
  hallazgo detectado y reparado, el desajuste de slug reportado pero jamás
  auto-aplicado, el manifest pidiendo re-mount, silencio fuera de un proyecto
  Kuraka, y las tres garantías del hook (calla si está sano, reporta sin bloquear,
  inerte fuera de Kuraka).

Estrenándolo se encontró de inmediato lo que buscaba: dos proyectos con la
proyección Codex de `run-audit` desactualizada respecto del vault. `--update` en
ambos y **los 15 proyectos quedaron en verde** (`kuraka-doctor --all` → rc 0).

### Corregido — El veredicto del RETRO no era contrato de nadie (2026-08-31)

Pregunta de partida: qué pasó con los RETROs que produjeron los agentes de
Antigravity. Están **archivados y completos** (camisassis 16/16, petsuite 56/56,
sisgovari; ningún archivo perdido), pero llegan al store con sus dos dimensiones
diagnósticas vacías: `verdict: ""` y `has_telemetry: false`. Un ciclo así aparece
en `projects/INDEX.md` como una fila sin veredicto, y `pattern-detector` no puede
compararlo con nada.

La causa no es de plataforma, y ese fue el hallazgo: **la línea
`## Confidence:` del ARCHIVO RETRO no estaba pedida en ningún lado**.
`skills/run-audit.md`, que define el documento, nunca la mencionó; lo que existe
es el contrato de salida del AGENTE, que en Claude sostiene el hook
`output_validate.py` (SubagentStop) y en el resto solo la prosa de
`discipline/output-validation.md` — y ambos hablan de la *respuesta*, no del
archivo. Por eso el agujero es transversal: 30% de los 189 ciclos del store
tienen veredicto, y los que faltan incluyen 35 de guai (Claude), 46 de petsuite
y los 16 de camisassis.

- **`skills/run-audit.md` §7** ahora declara el contrato del ARCHIVO: última
  línea `## Confidence: HIGH | MEDIUM | LOW`, con el porqué (lo parsea
  `find_verdict` hacia `meta.yaml` y hacia el INDEX cross-project) y la
  advertencia de no delegarlo en el recordatorio de la plataforma.
- **`_refresh_verdict`** — un ciclo ya archivado con veredicto vacío lo rellena
  solo en cuanto el RETRO gana su línea, sin `--force` (mismo criterio que la
  telemetría rezagada). Editar un RETRO viejo y re-correr el backup ahora basta.
- **`kuraka-doctor` chequea `verdict`**, acotado a lo accionable: solo el ÚLTIMO
  ciclo cerrado — el que todavía se puede arreglar — y menciona el histórico como
  contexto, para no convertir 47 archivos viejos en una tarea pendiente eterna.
- Tests: 2 casos nuevos en `test_cycle_archive.py` (la línea se vuelve veredicto
  archivado; un veredicto agregado después llega al ciclo ya archivado) y 1 en
  `test_doctor.py` (RETRO sin la línea → hallazgo).

Nota sobre la telemetría de Antigravity: ahí no hay `PostToolUse` que la escriba
sola (los hooks son solo de Claude), así que depende de la prosa manual de
`discipline/telemetry.md` — que entró el 23 de agosto, después de los 16 ciclos
de camisassis. Verificado que hoy esa prosa SÍ llega expandida a su mount.

### Corregido — El enforcement deja de ser Claude-only (2026-09-01)

Pregunta de partida: qué pasa con Codex y Antigravity. La posición documentada
del framework era «solo el *enforcement* es Claude-only; el resto recibe la
prosa» (`ROADMAP-CLAUDE-10.md` §98) — y eso es exactamente lo que falló:
camisassis, montado solo para Antigravity, cerró **16 ciclos de 16** sin
veredicto y sin telemetría, con la prosa correctamente expandida en su mount.
La prosa no es un control.

El control ahora vive donde **todas** las plataformas pasan sí o sí: los scripts
Python. La Fase 7 ya exigía «`kuraka-backup` sale 0», así que:

- **`kuraka-backup.py` no cierra un ciclo cuyo RETRO no tenga
  `## Confidence:`** — exit 1, con el estado igualmente respaldado (lo que queda
  abierto es el CICLO, no el backup). Alcance deliberado: lo que esta corrida
  archivó **más el último ciclo del store** (`kuraka_common.latest_cycle`) — sin
  esa segunda mitad bastaba re-correr el backup para blanquearlo, porque el
  ciclo ya archivado se saltaba. El montón histórico lo reporta el doctor, nunca
  bloquea. Telemetría ausente: warning explícito, no bloqueo (un veredicto es un
  juicio que el auditor debe dar; la telemetría puede no existir en una
  plataforma sin métricas). Excepción: `--allow-incomplete-retro`.
- **`retro_contract.py`** (hook nuevo, PostToolUse/Write, solo Claude) adelanta
  el mismo control al momento de escribir el RETRO: exit 2 una vez por archivo,
  con loop-guard, para que el agente agregue la línea antes de seguir.
- `kuraka-doctor` marca además **el último ciclo cerrado sin telemetría** — antes
  solo detectaba telemetría existente-pero-no-adjunta, así que un ciclo cerrado
  sin ninguna pasaba invisible.
- Tests: 5 casos nuevos en `test_cycle_archive.py` ejecutando el backup **contra
  un proyecto Antigravity** (sin hooks): no cierra sin veredicto, re-correr no lo
  blanquea, agregar la línea lo cierra, la telemetría avisa sin bloquear, y el
  escape es explícito. Más 6 en `test_retro_contract.py` para el hook.

Resultado por plataforma: en Claude hay prevención determinista al escribir; en
Antigravity / Cursor / Codex hay **bloqueo determinista al cerrar**, sin depender
de ninguna API de hooks del editor.

### Corregido — El mount dejaba de refrescar archivos para siempre (2026-09-01)

Encontrado al propagar lo anterior: 13 proyectos seguían con un `run-audit`
viejo pese a que cada `--update` reportaba éxito.

- **`sync_tree` traía la semántica `rsync --update`**: «si el destino es más
  nuevo, no copies». `restore_overrides` re-aplica los overrides con `copy2`, así
  que **cualquier archivo que alguna vez fue override quedaba permanentemente más
  nuevo que el vault y el mount dejaba de refrescarlo** — clavado en una versión
  vieja del framework incluso después de que el override desapareciera del store,
  y sin un solo mensaje. Ahora `copy_file` es *content-addressed*: escribe cuando
  el contenido difiere de lo que el mount debe dejar, y no escribe (ni toca
  mtimes) cuando ya coincide. El tuning local lo preserva el subsistema de
  overrides, que es el mecanismo diseñado para eso — nunca el negarse a copiar.
- Al quitar el guard salió a la luz lo que enmascaraba: el vault tiene 27 skills
  en **doble forma** (`skills/<n>.md` plana y `skills/<n>/SKILL.md`), y la copia
  del directorio pisaba el render de la plana (en `run-audit` diferían 44
  líneas). Regla explícita ahora en los tres montajes (Claude, Antigravity,
  Codex): **la skill plana es la fuente y es dueña de `SKILL.md`**; el directorio
  aporta solo sus archivos extra (`rules/`, `references/`).
- Gotcha operativo documentado en `CLAUDE.md`: editar el vault, montar, y volver
  a editar sin commitear genera una versión intermedia que no matchea ni el vault
  actual ni ninguna versión commiteada, así que se respalda como override falso y
  se re-aplica en cada mount. Fue el origen de este caso.

## [1.1.0] — 2026-08-01 (primer harvest)

### Añadido
- **`jira-ticket-sync`** — nuevo agente condicional pre-flow (fase 0), adoptado
  y generalizado desde el override custom de `sie-integraciones` (rutas ahora
  config-driven vía `kuraka.config.yaml`, no hardcodes del proyecto). Registrado
  en `MODEL-ROUTING.yaml` (tier `fast`), `scripts/sync-obsidian.sh` y la tabla
  de agentes condicionales de `skills/kuraka.md`.
- **Versionado de suite** — `SUITE-VERSION` + este changelog;
  `kuraka_common.write_mount_manifest` estampa `suite_version` en el manifest de
  mount; `archive_cycles` lo copia al `meta.yaml` de cada ciclo.
- **`/kuraka-harvest`** — comando (solo vault) que recolecta overrides de
  `projects/*/overrides/`, los clasifica (stale / tuning de proyecto / candidato
  core), detecta agentes custom nuevos, propone integraciones y gestiona el bump
  de versión.
- **Design source of truth** (venía sin commitear en el working tree, entra en
  esta versión): `frontend-developer` lee el diseño real (Pencil MCP/Figma) como
  fuente de verdad; `arki` Step 6b siembra `frontend-branding.md`; `inti`
  registra frame index al prototipar; `kuraka-wizard` detecta design files no
  registrados. `arki` además endurece el criterio "skeleton buildable AND
  runnable" (LL-007).

### Añadido — Tier 1 del harvest (P1–P15 de `HARVEST-2026-08-01.md`, aprobado por el usuario)
- **P1** `rules/16-agent-backup.md` reescrita: backup solo-orquestador vía
  `kuraka-backup.py`, subagentes jamás escriben el vault, nunca `--delete`
  (cierra el incidente 2026-06-13).
- **P2** Git solo-lectura para agentes de revisión/verificación
  (`kuraka-policies` §Agent Invocation Policy).
- **P3** Prior-Retro Application Check pasa a GATE de cierre: patch aplicado+
  verificado o rechazo por escrito; framework-tier → `OPEN FRAMEWORK DEBT` con
  contador; LL sin fila en INDEX = invisible (`final-auditor`, `run-audit`).
- **P4** Protocolo de confianza de digests: stamp `VERIFIED`, techo de contexto,
  rebuild en re-scope (`rules/17` T1).
- **P5** Overhaul T10: agente nuevo vs resume (T10.a), clasificación del patch
  (T10.b), tiers S/M/L (T10.c).
- **P6** Entorno de gates verificado: rebuild tras deps/migraciones, entorno no
  sombreado, ráfaga post-migración = falsa regresión (`rules/17` T9 +
  `kuraka-policies` §green).
- **P7** Re-probe de entorno por gate con re-poll (`kuraka.md` §3.9).
- **P10** Check de invalidación de caché por namespace (`code-reviewer`;
  recurrió en 3 proyectos).
- **P11** Tabla de paridad para flujos replicados / caminos duales
  (`story-refiner` 18b + `architect-reviewer` check 16).
- **P12** Smoke ejecutado por usuario como gate; ciclos auth/seguridad cierran
  `PENDING-SMOKE`, nunca DONE sin smoke (`kuraka.md` §6.8).
- **P13** Role-lock obligatorio en el preámbulo de toda invocación de subagente
  (`kuraka-policies`).
- **P14** Nueva `rules/19-evidence.md` (R-CUERPO / R-CONTROL / R-ESPEJO); el
  mount ahora monta también las rules 18 y 19 (la 18 no se montaba — gap
  pre-existente corregido).
- **P15** Contratos congelados nunca parafraseados; configs validadas con el
  parser real, no con grep (`kuraka.md` §General rules).

### Corregido
- **`detect_overrides` / `write_mount_manifest` / `restore_overrides` ignoran
  ficheros AppleDouble (`._*`)** — el snapshot de `facturacion-honorarios` era
  100% basura de metadata de macOS (78 ficheros `._*` tratados como overrides y
  re-aplicados en cada mount). Snapshot purgado del store.
- **P8** `aggregate-telemetry.py`: filtra `._*`, captura `UnicodeDecodeError`,
  duraciones null → `n/a` y fuera de promedios (propuesto en 4 retros de
  facturacion-honorarios sin aterrizar).
- **P9** `kuraka-mount.py`: `.playwright-mcp/` y `.pytest_cache/` añadidos al
  gitignore que escribe el mount (propuesto en 3 retros de guai).

### Resultados (harvest 2026-11-14)
- **172 ciclos** en 11 proyectos (petsuite 72, guai-home 49, possuite 11,
  editorial 10, azure 9, kuraka-control 7, sie-integraciones 7, piscosdalston 4,
  adela/clinica/cuadrante 1) — tras quitar los 85 duplicados de `remediation-…`.
- **Veredicto**: 113/172 (66%) con línea `## Confidence:` → 90 HIGH (80%),
  ~23 MEDIUM/MEDIUM-HIGH. 59 sin línea (petsuite 50). Pre-1.1.0: 40/123 (33%).
  El cierre obligatorio por script (2026-09) se nota: duplica la tasa de veredicto.
- **Retrabajo**: fix-runs casi en cada ciclo de azure/editorial (13–17 menciones
  por retro en editorial C08–C09); BLOCKERs tardíos desde el smoke 6.8; runs
  cortados por el techo de 100 turnos (editorial C06/C09, guai S4 ×3); 7 muertes
  por límite de sesión en guai; 8 falsos verdes (guai) + 2 (sie-integraciones).
  Gran parte del ruido de telemetría venía de bugs del framework (hook null,
  etiquetas `+`, regresión `8a9fe8b`) — corregidos en 1.2.0.
- **Deuda de framework abierta en los proyectos** (ledgers FD/F/FP) que motivó
  1.2.0: guai FD-1…16, editorial F-1…32, kuraka-control FD-16/FP-1…11, azure FD-3…26.

---

## [1.0.0] — baseline (estado a 2026-07-30, commit `0c51dd4`)

Estado del framework antes del primer harvest: 21 agentes, routing centralizado
en `MODEL-ROUTING.yaml` (gates de juicio → `fable`), mount cross-platform
(`kuraka-mount.py`), store unificado `projects/<slug>/` con backup/restore de
overrides, manifest de mount para distinguir staleness de tuning.

### Resultados
- Todos los ciclos archivados hasta la fecha tienen `suite_version: "unknown"`
  (anteriores al estampado); se atribuyen a esta baseline.
