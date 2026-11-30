# Mejoras de Kuraka — qué implementar, con qué fundamento y qué gana cada una

Fecha: 2026-11-28 · Rama: `mejoras/harvest-2026-11` · Suite base: 1.2.0

Este documento reúne todas las mejoras que salieron del tercer harvest, del
análisis del flujo, del experimento de repetición y del primer ciclo Directo real.
Para cada una digo si está fundamentada, con qué evidencia, y cómo mejora al
agente de desarrollo. Donde la evidencia es floja, lo digo.

## 1. Veredicto corto

Kuraka se volvió lento por tres causas medibles, no por la idea original:

1. **El paralelismo no ocurre dentro de una función.** Las historias comparten
   esquema y archivos; se ejecutan en serie y cada agente arranca con ~71K de
   contexto leyendo un resumen.
2. **Refinar historias era un andamio para modelos más débiles.** Hoy un modelo
   fuerte con todo el contexto rinde más que uno intermedio alimentado por
   documentos (10 de 24 puntos frente a 3–4 en la misma tarea).
3. **El harvest optimiza "que la falla no se repita" y no mide el tiempo.** Cada
   falla agrega una regla; nada quita. El resultado son ~100.000 palabras de
   prompts con contradicciones internas.

La dirección que recomiendo: **menos agentes escribiendo, el modelo más fuerte
implementando con contexto completo, y todo lo que hoy es disciplina en prosa
convertido en script o hook.** El sistema de automejora se conserva, pero con otra
función objetivo.

Hay un segundo problema, distinto, que el análisis de las PRs de azure dejó a la
vista (sección 8): **el retrabajo en revisión humana viene de PRs muy grandes y de
arreglos que crean fallos nuevos**, y eso no lo resuelve ni el ciclo normal ni
Directo. Necesita sus propias mejoras.

## 2. Cómo leer el fundamento

| Nivel | Significa |
|---|---|
| **Fuerte** | Medido en 2 o más proyectos, o en el experimento con juez ciego |
| **Medio** | Medido en un proyecto o un ciclo; la dirección es clara, la magnitud no |
| **Débil** | Razonamiento de ingeniería sin dato propio; hay que pilotarlo |

Fuentes: 327 ciclos archivados en `projects/`, 453 corridas del HOOK-LOG, 22
transcripts de sesión, el experimento de repetición del 2026-11-27 (S07, S08 y
GUAI-3583, este último también con control en Sonnet) y el ciclo C18 de
editorialcesarvallejo.

Límite general: el experimento son 3 tareas y un juez por corrida, y la lista de
24 puntos de GUAI-3583 se construyó con los fallos conocidos de Kuraka. Es una
señal fuerte, no una prueba.

---

## 3. Ya implementado en la rama

Todo esto tiene tests (261 en `tests-vault/`, 34 nuevos) y está en "Sin publicar"
del changelog. Falta validarlo en ciclos reales antes de fusionar.

### 3.1 Medición (sin esto no se puede evaluar nada más)

| Mejora | Mecanismo | Fundamento | Qué gana |
|---|---|---|---|
| Libro de ajustes por ciclo (`find_ajustes` sin emparejar por fecha/ticket) | script | **Fuerte** — estimator-v2 y azure | La tasa de aceptación deja de mezclar ciclos |
| Etiqueta de aceptación con rondas reales + `delegada` | script | **Fuerte** — 4 proyectos | "Primera ronda" significa que alguien probó y no pidió nada |
| Telemetría limitada a la sesión del ciclo | script + `CLAUDE_CODE_SESSION_ID` | **Fuerte** — un ciclo marcaba 14,6M cuando fueron 675K | Los costos por ciclo dejan de estar inflados |
| Gasto real de la sesión principal en `meta.yaml` | script (lee el transcript) | **Fuerte** — el orquestador es ~50% del costo y no se medía | Se puede comparar Directo y delegado con el mismo número |
| `mode` normalizado a un conjunto fijo | script | **Fuerte** — 37 formas distintas en 327 ciclos | Comparar por modo sin limpiar a mano |

### 3.2 Gates y retrabajo

| Mejora | Mecanismo | Fundamento | Qué gana |
|---|---|---|---|
| `kuraka-testlock verify --all` y desbloqueo solo del usuario | script | **Fuerte** — estimator-v2 (2 ciclos) y azure (3) | Un ciclo no rompe en silencio los tests bloqueados de otro |
| `output_validate` lee el informe realmente entregado | hook `SubagentStop` | **Medio** — editorial (25 paradas para 17 entregas) | Menos reemisiones espurias de informes |
| Detector de overrides ignora packs de terceros | script | **Fuerte** — 485 de 510 archivos del store eran ruido | Los proyectos dejan de congelarse en versiones viejas |
| `workflow.pre_review_cmd` (checker del proyecto antes de revisar) | config + prosa | **Medio** — azure, 5 retros, ~375K por ciclo | Lo mecánico lo encuentra un script, no un revisor |
| Formateadores solo sobre archivos propios | prosa (1 línea) | **Fuerte** — 6 ciclos en 2 proyectos | Menos diffs de ruido y tests bloqueados reescritos |
| Requisito pegado guardado en `sources/` | prosa (1 línea) | **Medio** — estimator-v2 (32 citas desplazadas) | El analista trabaja sobre la fuente, no sobre un resumen |
| El orquestador guarda los informes de revisión | prosa (1 línea) | **Fuerte** — 3 proyectos | Deja de depender de qué instrucción contradictoria gane |
| Re-sonda tras arreglar un CRITICAL/HIGH | prosa (1 línea) | **Medio** — editorial, 1 ciclo, severidad alta | Un arreglo de seguridad no sale sin verificar |
| `git add -A` antes de mutar (regla 23) | prosa (1 línea) | **Medio** — possuite y editorial | No se pierde trabajo sin commit |
| Regla 17 con `paths:` (solo orquestador) | frontmatter de regla | **Medio** — verificado en la documentación, no en ejecución | ~7K tokens menos por cada subagente lanzado |

### 3.3 Modo Directo con revisión

| Pieza | Mecanismo | Fundamento |
|---|---|---|
| Un ejecutor con todo el contexto + un revisor independiente | skill `kuraka-directo` | **Fuerte en costo** (6–18× menos en 3 tareas; C18 ~3× menos por línea). **Medio en calidad** (empate a igual modelo, n=3) |
| Preguntas en una tanda con lista fija por estado nuevo | prosa del skill | **Fuerte en el problema** (23% del retrabajo y 8 de 12 ajustes son de especificación). **Débil en la solución**: la lista es nueva y solo se usó una vez |
| Escenarios de prueba manual acordados al inicio | prosa del skill | **Débil** — razonable, sin medir todavía |
| Preflight obligatorio antes de escribir código | hook `PreToolUse` | **Medio** — falló en C18; el hook solo ve Write/Edit |
| Segunda revisión obligatoria tras un bloqueante | script (`kuraka-close`) | **Medio** — falló en C18; probado contra sus informes reales |
| Gates registrados antes de revisar | prosa + aviso del script | **Medio** — los 3 bloqueantes de C18 eran tests rotos. Lo registra el modelo: ver 4.3 |
| Aviso de sesión cargada | script (preflight) | **Fuerte** — 82% del costo de C18 fue contexto releído |

---

## 4. Pendientes que recomiendo, en orden

> **Estado al 2026-11-28:** ya están implementados en la rama 4.1 (oficio por
> capa, `kuraka-oficio.py`), 4.3 (runner de gates, `kuraka-gates.py`), 4.6
> (recorrido de pantallas por disparador) y 4.7 (contratos con respuestas
> reales, como regla del skill), además de 8.3.1 a 8.3.7 (`kuraka-prcheck.py` y
> el modo `/kuraka-ronda`). Siguen pendientes 4.2, 4.4, 4.5, 4.8, 4.9, 4.10 y 4.11.
> Nada de esto se ha probado todavía en un ciclo real.

### 4.1 Cargar el oficio de cada capa en Directo
- **Qué:** al implementar, la sesión lee las reglas del developer de las capas que
  toca (`backend-developer-rules.md`, `frontend-developer-rules.md`), los añadidos
  del proyecto para ese agente (`.claude/project/agents/*.append.md`) y las
  lecciones que le aplican. Si el pedido referencia un diseño, abrirlo es
  obligatorio antes de escribir la pantalla.
- **Fundamento: Medio.** Es un hueco que introdujo el modo: hoy Directo no carga
  lo que el harvest fue aprendiendo por agente (editorial tiene 6 añadidos y más
  de 50 lecciones). No hay un fallo medido todavía; en C18 el modelo leyó las
  convenciones por su cuenta.
- **Qué gana:** conserva el aprendizaje acumulado pagándolo una vez por ciclo, no
  una vez por agente.
- **Mecanismo:** prosa del skill + un script que arme el paquete de lectura por
  capa (más fiable que pedirle al modelo que lo busque).

### 4.2 Que el harvest tenga función objetivo
- **Qué:** el harvest solo integra una mejora si no empeora tiempo, costo real y
  aceptación en primera ronda. Toda regla nueva es un script o lleva fecha de
  revisión. Borrar cuenta como mejora. El experimento de repetición pasa a ser un
  paso fijo: 2–3 ciclos cerrados re-ejecutados con la versión nueva.
- **Fundamento: Fuerte en el diagnóstico** (el vault tiene ~100.000 palabras y
  contradicciones documentadas con archivo y línea; 8–11 parches de prosa por
  ciclo en editorial). **Débil en la solución**: nunca se probó un harvest así.
- **Qué gana:** es lo único que evita volver al mismo punto en seis meses.
- **Mecanismo:** `kuraka-eval` ya ejecuta agentes en sandbox; extenderlo a repetir
  ciclos. Los datos ya están en `meta.yaml` (`sesion_*`, `aceptacion`, `retrabajo`).

### 4.3 Runner de gates determinista
- **Qué:** un script (`kuraka-gates.py`) que ejecuta los comandos del config y
  escribe el registro con sus códigos de salida. La sesión deja de declararlos.
- **Fundamento: Medio.** En C18 la revisión se lanzó con tests rotos. Hoy el
  cierre comprueba que el registro exista, no que sea cierto.
- **Qué gana:** un revisor nunca más gasta tokens en reportar un test rojo.
- **Mecanismo:** script; `kuraka-preflight` ya sabe correr los gates del config.

### 4.4 Tope de prosa y limpieza de contradicciones
- **Qué:** presupuesto duro para lo que carga el orquestador (hoy ~37K tokens
  estáticos); la narrativa de incidentes sale a `EVIDENCE.md`; un test del vault
  falla si se supera el tope. Resolver las contradicciones listadas (fase 7
  "nunca se corta" y "se omite"; criterios Lite 7 y 9; 11 modos en un archivo y 4
  en otro) y dejar 4 modos más Directo en una sola tabla.
- **Fundamento: Fuerte.** Medido con conteos y pares archivo:línea. El orquestador
  relee ese texto en cada turno.
- **Qué gana:** menos costo por turno y, sobre todo, que el modelo no pueda
  justificar una cosa y su contraria con texto del propio vault.

### 4.5 Paralelismo entre tickets, no dentro de uno
- **Qué:** varios ciclos Directo a la vez sobre partes independientes del roadmap,
  cada uno en su worktree de git.
- **Fundamento: Débil.** Es razonamiento, sin dato propio. Lo que sí está medido es
  lo contrario: dentro de un ciclo el paralelismo no ocurrió (`parallel_implementation:
  false`, developer de backend 7 corridas en serie).
- **Qué gana:** es la forma de cumplir el objetivo original de Kuraka. El límite
  pasas a ser tú validando.
- **Riesgo:** conflictos de migraciones y de esquema entre ramas. Hay que elegir
  tickets que no compartan tablas. Pilotar con 2 antes de generalizar.

### 4.6 Recorrido de pantallas por disparador en Directo
- **Qué:** si el cambio toca frontend, lanzar `e2e-tester` una vez sobre los
  escenarios acordados, en paralelo con los revisores.
- **Fundamento: Medio.** Es una capacidad que el ciclo delegado tenía y Directo
  perdió. En C18 las pantallas nuevas no tienen prueba automática de punta a punta.
- **Qué gana:** tu validación manual deja de ser la única red para la interfaz.

### 4.7 Tests de contratos externos con respuestas reales
- **Qué:** una carpeta de respuestas capturadas del sistema externo; los tests de
  esos clientes las usan. Un campo sin captura se marca "sin verificar".
- **Fundamento: Medio.** El único bloqueante de Kuraka en GUAI-3583 fue leer un
  campo del ERP distinto al que la sonda había verificado, con tests en verde.
- **Qué gana:** el fallo aparece en el test y no en tu prueba manual.

### 4.8 El modelo más fuerte escribe el código también en el ciclo delegado
- **Qué:** subir `backend-developer` y `frontend-developer` de tier en
  `MODEL-ROUTING.yaml`.
- **Fundamento: Medio.** 10 de 24 con Opus frente a 3–4 con Sonnet, en una tarea.
  La dirección es consistente con S07/S08, pero es un solo caso difícil.
- **Costo:** encarece el ciclo delegado. Por eso es decisión tuya y no lo apliqué.
- **Hallazgo relacionado:** en azure los revisores de juicio corrieron en Sonnet
  cuando el ruteo dice tier alto. Conviene revisar con qué plan está montado.

### 4.9 Limpieza del store de overrides y overrides explícitos
- **Qué:** borrar los overrides obsoletos (editorial 6, possuite/claude 13, sie-v2
  2) y los packs ya guardados; a futuro, que un override de archivo completo se
  declare en el config en vez de detectarse por diferencia.
- **Fundamento: Fuerte.** POSSuite corre con un orquestador de 713 líneas sin fase
  6.9 ni tests primero, congelado por un override falso. Este subsistema tuvo tres
  defectos nuevos en un solo harvest.
- **Pendiente de tu confirmación:** borra datos del store y toca proyectos.

### 4.10 Un ciclo no termina sin cerrarse
- **Qué:** hook `Stop` que, si hay un ciclo Directo activo ya aceptado y sin
  `kuraka-close`, lo recuerda antes de terminar el turno. Y decidir si un ciclo
  `sin-registro` de validación bloquea el cierre.
- **Fundamento: Fuerte en el problema** (~100 ciclos abiertos sin RETRO; 8 de 29
  recientes sin validación registrada). **Débil en el hook**: no lo he probado.

### 4.11 Menores, cuando haya tiempo
| Mejora | Fundamento |
|---|---|
| Quitar artefactos sin lector (`DASHBOARD.md`, JSON de telemetría curado, `AJUSTES-*.md`) | **Medio** — nadie los consume |
| Fusionar agentes solapados (dos de migraciones, dos de despliegue, `arki`/`amauta`) | **Medio** — mantenimiento, no costo por ciclo |
| Auditor final como script + RETRO corto también en el ciclo delegado | **Medio** — 6,5% del costo sin defectos evitados medidos |
| `test-engineer` no precarga 5 skills | **Medio** — ~3–4K por invocación |
| Presupuestos sobre gasto real, no sobre contexto final | **Fuerte** — el aviso salta en el 79% de las corridas y ya no informa |
| Ciclos duplicados cuando un RETRO existe con dos nombres | **Medio** — azure, falta definir el criterio |
| Vigilar escrituras por terminal en Directo | **Débil** — el hook no las ve; la alternativa barata es comparar el diff al cerrar |

---

## 5. Lo que no recomiendo

- **Más reglas en prosa para fallas puntuales.** Es el mecanismo que nos trajo aquí.
- **Más agentes especializados.** Cada uno agrega arranque, traspaso y mantenimiento.
- **Fijar un modelo en el skill Directo.** Rompe en planes con techo en Sonnet; mejor heredar el de la sesión.
- **Llevar Directo a Cursor, Antigravity o Codex ahora.** Depende de un hook y de un revisor que solo existen en Claude Code; primero hay que saber si funciona.
- **Ignorar diferencias de `model:` en el detector de overrides.** Borraría un cambio de modelo hecho a propósito.
- **Abandonar el ciclo delegado todavía.** Con tres tareas no alcanza para retirarlo.

## 6. Por qué scripts y hooks en vez de prosa

Lo que más aprendí de estos datos como ingeniería de agentes:

- **Una regla en prosa se cumple casi siempre; un hook, siempre.** En C18 el modelo
  se saltó tres reglas del skill que había leído una hora antes. Los proyectos lo
  descubrieron por su cuenta: en editorial lo que funcionó de forma medible fueron
  sus scripts, no sus 65 reglas.
- **La prosa se paga en cada turno; el script, nunca.** 37K tokens de proceso
  releídos unas 370 veces por ciclo.
- **Qué hook sirve para qué**, según lo que verifiqué en este trabajo:
  - `PreToolUse` sobre Write/Edit: impedir una acción (guarda de escritura, preflight obligatorio). No ve lo que se escribe por terminal ni el lanzamiento de subagentes.
  - `SubagentStop`: leer el costo y el informe real del agente desde su transcript.
  - `SessionStart`: revisar el estado al abrir.
  - Variable `CLAUDE_CODE_SESSION_ID`: atar un ciclo a su sesión sin pedirle nada al modelo.
  - Reglas con `paths:`: cargar texto solo donde aplica.
- **Lo que un hook no puede decidir se comprueba al cerrar**, con un script que
  niega el cierre. Es el patrón de `kuraka-close`, y funciona en cualquier plataforma.

## 7. Orden sugerido y cómo saber si funcionó

1. Fusionar lo de la sección 3 tras 2–3 ciclos reales sin sorpresas.
2. 4.1 (oficio por capa) y 4.3 (runner de gates): cierran huecos del modo nuevo.
3. 4.4 (tope de prosa) y 4.9 (store): bajan costo y desbloquean proyectos congelados.
4. 4.2 (harvest con función objetivo): antes del próximo harvest.
5. 4.5 a 4.8: pilotos, uno por vez, para poder atribuir el efecto.
6. Para el retrabajo en PRs, el orden propio está en 8.4: va en paralelo con lo
   anterior porque ataca una causa distinta.

Medidas por ciclo, ya disponibles en `meta.yaml`:

| Qué mirar | Campo | Esperable si funciona |
|---|---|---|
| Costo real | `sesion_*` + `tokens_total` | Baja frente a ciclos delegados de tamaño parecido |
| Retrabajo | `retrabajo` | Igual o menor |
| Aceptación | `aceptacion`, `ajustes_total`, `ajustes_falto` | Más `primera-ronda`, menos `falto-*` |
| Invocaciones | `invocaciones` | 1–4 en Directo |

Si el costo baja pero los ajustes suben, el modo está ahorrando a costa de la
calidad y hay que frenarlo.

## 8. El repo con mucho retrabajo: guai-agents-platform-azure

Revisé las 400 PRs del repo (mayo a noviembre de 2026) y clasifiqué una por una
las observaciones de las tres PRs grandes de Carlos (#366, #378, #394) y de seis
PRs de otros autores con los mismos revisores. El recuento es de un analista por
PR, con un margen de ±10%; las estimaciones de rondas evitables son estimaciones.

### 8.1 Qué muestran los datos

| Desde octubre | PRs | Líneas añadidas (mediana) | PRs con cambios pedidos | Rondas de cambios pedidos |
|---|---|---|---|---|
| Carlos | 14 | 1.848 | 3 | 21 |
| Manuel | 32 | 226 | 19 | 28 |
| Renzo | 31 | 1.095 | 9 | 15 |
| Alex | 25 | 427 | 0 | 0 |

- **El problema no es la densidad de defectos.** Por cada mil líneas, las PRs de
  Carlos reciben 3,7 observaciones; las seis de comparación, 14,2. Los revisores
  encuentran los mismos tipos de problema en ambos grupos.
- **El problema son las rondas dentro de una misma PR:** 12 en #366 (+18.622
  líneas, 182 archivos, 97 commits) y 8 en #378 (+9.886, 148 archivos). Nadie más
  pasó de 4. Once de las 14 PRs de Carlos se aprobaron sin pedir cambios.
- **El tamaño predice las rondas en todo el equipo:** menos de 300 líneas, 0,14
  rondas de media; más de 3.000, 2 rondas.
- **El 60% de las observaciones son sobre código escrito durante la revisión.**

| | #366 (136 obs.) | #378 (88 obs.) |
|---|---|---|
| Sobre el código con el que se abrió la PR | 18% | 17% |
| Sobre código nacido de arreglar una ronda anterior o de alcance añadido | 59% | 60% |
| Repetición de algo ya pedido | 15% | 23% |

- **El alcance creció con la PR abierta.** En #366 se añadió un flujo nuevo tras la
  ronda 2 y casi todo lo posterior trata de él; la PR original estaba aprobable en
  ese punto. En #378 los revisores pidieron tres veces separar cambios.
- **La mayoría son defectos de lógica** (57% en #366, 39% en #378). En #366, unos
  27 de 77 son de concurrencia y todos los bloqueantes desde la ronda 4 lo son.
- **`validar-pr` daba "aprobable" en cada ronda** y casi todas recibieron
  bloqueantes humanos. Les pasa igual a Manuel y a Renzo. No ejecuta carreras ni
  ve regresiones entre arreglos.
- **`validar-pr` también generó observaciones.** Para cumplir su regla de tamaño
  se movió un archivo y se partió una función dentro de #378; 5 de las 10
  observaciones de la ronda siguiente fueron sobre ese código.
- **Cinco bloqueantes de #378 ya estaban declarados por el autor** como "límite
  conocido" o "fuera de esta PR".
- **En #394, 6 de 19 observaciones** dicen que el código contradice una respuesta
  de negocio que ya estaba en Jira.
- **Ningún revisor critica que el código sea de IA.** Sí señalan restos del
  framework: tests que citan `TEST-PLAN-…` o «freeze §8», un borrador del
  orquestador pegado en un comentario y el pie «Generated with Claude Code».
- **La revisión estricta empezó en noviembre:** todos los "cambios pedidos" del
  repo son de ese mes (44 de Alex, 18 de Manuel).

### 8.2 Qué cubre la versión nueva y qué no

| Causa del retrabajo | ¿La cubre lo ya hecho? | Por qué |
|---|---|---|
| Estilo, duplicados, constantes fijas | **Sí** | `pre_review_cmd` (3.2). Quita un 25–37% de las observaciones, pero ninguna ronda: todas tenían además un bloqueante de lógica |
| Defectos en el código original | **En parte** | Modelo fuerte escribiendo (4.8) y segunda revisión (3.3) |
| Arreglos que crean fallos nuevos | **No** | Ni el ciclo normal ni Directo tienen una forma de responder a una revisión |
| Alcance que crece durante la revisión | **No** | Nada lo impide hoy |
| Carreras y cerrojos | **No** | Ningún revisor automático las ejecuta |
| Código que contradice a negocio | **En parte** | Las preguntas de Directo no sirven cuando la respuesta ya existía |
| Choques con otras PRs y cabezas de migración | **No** | No hay chequeo antes de abrir |

Conclusión: **Directo abarata cada ronda, pero no reduce cuántas hay.** La causa
principal de este retrabajo es el ciclo de arreglo sobre arreglo dentro de PRs
muy grandes, y eso necesita mejoras propias.

### 8.3 Mejoras que salen de este análisis

#### 8.3.1 Alcance congelado al abrir la PR
- **Qué:** una PR, un asunto. Lo que negocio pida con la PR abierta va en otra PR.
  Tope de tamaño configurable; por encima, dividir antes de pedir revisión.
- **Fundamento: Fuerte.** Tamaño y rondas correlacionan en todo el equipo; en
  #366 el flujo añadido tras la ronda 2 concentra casi todas las rondas siguientes.
- **Qué gana:** estimado 4–5 de las 13 rondas de #366 y 2–3 de las 8 de #378. Las
  rondas no desaparecen todas: parte se muda a PRs más pequeñas, que no se
  bloquean entre sí ni arrastran fusiones de `develop`.
- **Mecanismo:** `pr_gate` ya bloquea `gh pr create` sin informe aprobable; puede
  medir líneas, archivos y número de tickets en el diff. El crecimiento posterior
  se detecta comparando el diff actual con el de la primera revisión.

#### 8.3.2 Modo de "ronda de respuesta" a una revisión
- **Qué:** un modo propio para contestar a un revisor. Tabla observación → cambio;
  arreglo mínimo por observación, con su test en rojo primero; sin refactors y sin
  alcance nuevo; revisión independiente del delta antes de subirlo; no elegible
  para Lite.
- **Fundamento: Fuerte.** El 59–60% de las observaciones de dos PRs son sobre
  código escrito durante la revisión. En azure, 8 de 14 ciclos recientes eran
  rondas de respuesta y ninguno tenía un modo pensado para eso.
- **Qué gana:** ataca la causa que nada más cubre.
- **Mecanismo:** skill corto + el mismo control de segunda revisión de
  `kuraka-close`; la tabla de cobertura se entrega al revisor.

#### 8.3.3 Revisión de concurrencia por disparador
- **Qué:** si el cambio toca cerrojos, tareas programadas, webhooks o reintentos:
  decidir una vez quién reclama el recurso y en qué orden se bloquea, y probarlo
  con dos sesiones reales y mutaciones antes de pedir revisión.
- **Fundamento: Medio.** Una sola PR, pero con unos 27 defectos y todos sus
  bloqueantes tardíos. Es lo que el revisor humano hace a mano y los automáticos no.
- **Qué gana:** el tipo de defecto más caro de #366 deja de descubrirse ronda a ronda.
- **Mecanismo:** disparador en el skill + un revisor con instrucciones de ejecutar
  carreras; el patrón `FOR UPDATE` seguido de una llamada externa se puede
  detectar con un script.

#### 8.3.4 El checker solo mira las líneas tocadas
- **Qué:** las reglas de tamaño y estilo se aplican al diff, no al archivo entero,
  y nunca obligan a refactorizar dentro de la misma PR. Lo heredado se anota para
  una PR de limpieza.
- **Fundamento: Medio.** En #378 el refactor forzado por `validar-pr` originó la
  mitad de las observaciones de una ronda; en #379, #365 y #389 condicionó el alcance.
- **Qué gana:** el checker deja de fabricar código nuevo que revisar.

#### 8.3.5 Chequeo de choques antes de abrir la PR
- **Qué:** `git merge-tree` contra las PRs abiertas y comprobación de las cabezas
  de migración; si hay choque, se avisa antes de pedir revisión.
- **Fundamento: Fuerte.** Aparece en 8 rondas de #366 y 7 veces en #378.
- **Mecanismo:** script de 0 tokens.

#### 8.3.6 Respuestas de negocio trazadas y límites cerrados
- **Qué:** una tabla de cada decisión de negocio (ticket, comentarios, respuestas)
  contra el lugar del código que la cumple, entregada con la PR. Y los "límites
  conocidos" se cierran o se acuerdan con el revisor antes de pedir revisión.
- **Fundamento: Medio.** 6 de 19 observaciones de #394 y 5 bloqueantes de #378.
- **Qué gana:** dejan de llegar como bloqueante cosas que el autor ya sabía.

#### 8.3.7 Limpiar los restos del framework antes de la PR
- **Qué:** un chequeo que falla si el diff o la descripción citan planes, freezes,
  números de línea de documentos internos, borradores del orquestador o el pie
  «Generated with Claude Code».
- **Fundamento: Medio.** Señalado por los revisores en #366 y #378. Directo ya
  reduce el origen, porque no produce planes ni freezes.

### 8.4 Orden para este repo

1. 8.3.1 (alcance congelado) y 8.3.5 (choques): scripts, efecto inmediato.
2. 8.3.2 (ronda de respuesta): es donde está el 60% de las observaciones.
3. 8.3.4 (checker sobre líneas tocadas): evita que el control cree trabajo.
4. 8.3.3 (concurrencia) y 8.3.6 (trazado): por disparador.

Para saber si funcionó: rondas de "cambios pedidos" por PR y porcentaje de
observaciones sobre código escrito durante la revisión. Hoy son 12 y 8 rondas, y
un 60%.

## 9. Segundo ciclo real en Directo (editorial C19a) y comparación con el mercado

### 9.1 Qué midió C19a (2026-11-28)

| | C19a (Directo) | C18 (Directo) | C16 (delegado) |
|---|---|---|---|
| Costo ponderado | 13,9 M (10,8 sesión + 3,1 revisores) | 14,3 M | 25,2 M |
| Tamaño | L, 2.858 líneas añadidas | — | — |
| Tiempo hasta pedir validación | 3 h 55 min | — | — |
| Bloqueantes o críticos en revisión | 0 | — | — |

El proceso se cumplió (alcance partido antes de escribir, preguntas en tanda,
gates medidos en verde antes de la revisión, cuatro revisores con hallazgos
reales). El costo no bajó: el contexto creció de 71 K a 685 K y releerlo explica
8,7 M de los 10,8 M de la sesión. El 68 % del tiempo fue esperar cinco corridas
de una suite de 32 minutos. 70 de 74 ediciones de código se hicieron por Bash,
fuera de la vista del guard.

### 9.2 Implementado tras C19a (commit `ec9413b`)

- `kuraka-gates`: gates baratos primero; la suite no arranca con uno en rojo.
- `workflow.gate_timeout` en el config, para preflight y gates.
- Aviso de corte de sesión a partir de 300 K y `/kuraka-directo --continuar <REQ>`.
- `orchestrator_guard` lee también las escrituras por Bash (detección estática,
  sin probar en una sesión viva).
- Skill: Edit/Write en vez de scripts, pruebas enfocadas al construir y suite
  completa dos veces.

### 9.3 Cómo se compara con la práctica conocida

Escrito de memoria, sin búsqueda.

| Lo que hace Kuraka | Referencia | Qué dice la práctica |
|---|---|---|
| Ciclo normal: roles en fases | BMAD-method, GitHub Spec Kit, Amazon Kiro | Patrón establecido; se le critica la lentitud y rinde menos cuanto mejor es el modelo. |
| Varios agentes dentro de un ticket | Anthropic («Building effective agents», sistema de investigación multiagente), Cognition («Don't build multi-agents») | Sirve para trabajo ancho e independiente; en código acoplado pierde contexto y cuesta varias veces más. |
| Directo: un ejecutor y un revisor independiente | Recomendación actual para Claude Code | Alineado. |
| Hooks y scripts en vez de prosa | Práctica estándar | Alineado. |
| PRs pequeñas, alcance congelado | DORA, lotes pequeños | La evidencia más sólida de todas. |
| Harvest automejorable | Archivos de lecciones y reglas | Común; falta exigir que cada cambio mejore una medición. |

Lo propio y poco común: el registro literal de ajustes del usuario, el costo
real por ciclo y los gates medidos por script.

### 9.4 Sugerencias, en orden

1. **Cuatro números para decidir:** costo por ciclo, tiempo hasta validación,
   ajustes del usuario y rondas por PR. Un cambio a Kuraka entra solo si mueve
   alguno.
2. **Acelerar la suite del proyecto** (editorial: 32 min). Paralelizar con
   `pytest-xdist` o separar por marcadores. Trabajo del proyecto, no de Kuraka.
3. **Paralelismo entre tickets, no dentro de uno:** un worktree y una sesión
   Directo por ticket independiente.
4. **Ciclos S o M.** Un ciclo L lleva el contexto a 600 K o más.
5. **Entorno de validación listo:** cuentas semilla con contraseña conocida
   (en C19a cinco escenarios no los recorrió nadie).
6. **Subir `migration-reviewer` de Haiku** en `MODEL-ROUTING.yaml` (decisión del
   usuario).
7. **Harvest con presupuesto de prosa:** por cada regla que entra sale otra; lo
   que un script hace cumplir se borra del texto. Refuerza 4.2 y 4.4.
8. **Banco de 5 a 10 tickets cerrados** para repetir antes de fusionar cambios de
   Kuraka.
9. **Ciclo delegado solo donde rinde:** discovery, arquitectura, auditorías y
   proyectos nuevos. Tickets sobre código existente, en Directo.

### 9.5 Memoria (implementado el 2026-11-29)

Problema medido: editorial tenía 54 lecciones y una capa de ~49 K palabras, con
alcance por agente y ninguna por código; nada caducaba.

- **Alcance por código.** Una lección con `paths:` o `keywords:` en su
  encabezado solo se lista cuando el cambio la activa (`kuraka-oficio --req`).
  Sin alcance declarado se comporta como antes. `modos: [delegado]` marca las
  que hablan del ciclo delegado: Directo y Ronda no las reciben.
- **Índice entre proyectos.** `kuraka-memoria.py buscar` consulta lecciones,
  retros y ajustes de todo el store (SQLite con búsqueda de texto, sin servidor).
  `kuraka-oficio --req` sugiere hasta tres lecciones de otros proyectos.
- **Uso y caducidad.** Cada entrega queda registrada; el cierre marca las que
  sirvieron (`sirvio`); `caducas` lista las que no sirven en N ciclos y las que
  sirvieron dos o más veces, que deben pasar a ser un chequeo.
- **Migración.** `sugerir-rutas` propone el alcance desde las rutas que cada
  lección nombra; no escribe sin `--aplicar`.

Sin verificar: el efecto real en tokens (hace falta un ciclo con las lecciones
ya migradas) y la calidad de las rutas propuestas, que hay que revisar a mano.

### 9.6 Tercer ciclo en Directo (editorial C19b, 2026-11-29)

Medido hasta los gates en verde (falta revisión, validación y cierre):

| | C19a (cerrado) | C19b (hasta gates) |
|---|---|---|
| Tiempo | 3 h 55 | 5 h 29 |
| Gasto ponderado | 13,9M con revisores | 10,9M sin revisores |
| Contexto máximo | 685K | 695K |
| Suites completas de backend | 5 | 5 (36–49 min cada una) |
| Lecciones entregadas | 48 | 17 |
| Ediciones de código por Bash | 70 de 74 | 0 (78 `Write`, 28 `Edit`) |

Qué falló y qué se cambió (commit de esta sección):

- **Una lección con alcance por ruta no llegó** (`LL-011`, pruebas de registro):
  el oficio corre antes de que exista código. Costó dos suites. Ahora
  `kuraka-gates` evalúa las lecciones contra el diff antes de las suites.
- **Una suite repetida para saber qué prueba falló.** Ahora queda la salida
  completa y se listan las fallidas.
- **El corte llegó con 692K.** Ahora avisa también en rojo, desde el oficio y
  en los gates rápidos de cada capa.
- **Línea base medida dos veces sobre un código con verde de una hora antes.**
  Ahora se reutiliza ese verde y el límite de tiempo se aprende.

Sin resolver: la suite de editorial (49 min). Medido: ~1.330 casos construyen
la aplicación completa (746 ms cada vez, ~17 min); el hash de contraseñas pesa
~25 s; corre en serie con 14 núcleos. Es trabajo del proyecto, no del vault.
La sugerencia de lecciones de otros proyectos se ejecutó y no aportó (tres
lecciones genéricas de proceso).

### 9.7 Cierre de C19b y ajustes (2026-11-29)

Cerró en 8 h 07 (C19a: 3 h 55), 18,2 M ponderados (14,1 sesión + 4,0 revisores), confianza MEDIUM, aceptación
delegada, 0 ajustes. ~4 h 15 fueron seis suites completas de backend; ~2 h 20, espera del usuario. La revisión
encontró un HIGH de migración y 8 IMPORTANT, todos corregidos; un HIGH de seguridad quedó fuera por decisión del
usuario. La sesión nunca se cortó: se reanudó dos veces en la misma ventana y llegó a 814K.

| Problema | Ajuste |
|---|---|
| Suite completa antes y después de la revisión (49 + 58 min) | `kuraka-gates --pre-revision` deja la suite lenta para después de los arreglos |
| Dos corridas por tres pruebas de registro (segunda vez) | `workflow.smoke_cmd`, gate rápido antes de las suites |
| `--continuar` en la misma sesión | el preflight falla con `[continuar]`; una sesión pesada no arranca una suite lenta |

Pendiente: cuentas de los escenarios verificadas al acordarlos; lista de hallazgos aplazados que el preflight
del ciclo siguiente muestre; velocidad de la suite en editorial.

### 9.8 Relevo automático (2026-11-30)

C20 se dividió en partes y cada corte pidió `/clear` + `--continuar` a mano (4 sesiones). `kuraka-relevo.py`
lanza sesiones `claude -p` nuevas hasta que el ciclo necesita al usuario. La sesión interactiva queda liviana
(preguntas, decisiones, validación) y espera la notificación. Decisiones del usuario: permisos por lista de
comandos (no `--dangerously-skip-permissions`) y partes en paralelo cuando no se tocan.
