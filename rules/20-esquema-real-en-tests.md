# Regla 20 — Lo que los tests ejercitan se DERIVA del sistema real, nunca se declara

> Propuesta en RETRO-REQ-20260825-registro-cliente-roto de PetSuite (§6); aplicada
> en REQ-20260825-mascotas-del-usuario (2026-08-29). Generalizada en el harvest
> 2026-12 (estimator-v2 FD-4: la versión anterior imponía rutas de PetSuite a todo
> proyecto; possuite FD-8: un fake de Redis que «pasaba» con el login roto).

Motivada por defectos que sobrevivieron a suites 100 % verdes: una tabla
inexistente en producción, una columna inventada por un fixture y un token falso
que ningún test ejercitaba (PetSuite); un refresh que respondía 503 con la suite
en verde porque seis fakes de `eval` devolvían lo esperado (possuite RT-1).
Mecanismo común: el test y el código compartían la misma alucinación.

1. **El esquema de los tests sale de UN helper del proyecto**, declarado en su
   capa (`.claude/project/conventions/`), que lo deriva del esquema real (dump o
   migraciones versionadas, con la fuente en su docstring). Ningún test crea
   tablas a mano fuera de ese helper; si falta una, se añade AL HELPER.
   *Ejemplo:* PetSuite — `tests/Support/RealSchemaFixtures.php` derivado de
   `petsuite_backup.sql`; ningún `Schema::create` fuera de él.
   **Gate (code-reviewer):** el grep de creación de esquema del stack
   (`Schema::create`, `CREATE TABLE`, `Base.metadata.create_all`, …) en `tests/`
   solo puede caer dentro del helper. Fuera = IMPORTANT.
2. Toda columna NUEVA que el código del ciclo referencie se verifica contra el
   esquema real (dump + migraciones) antes de usarla, con el comando pegado.
   «El fixture la tiene» NO es evidencia: el fixture es un derivado.
3. El helper hereda el retraso del dump: cuando el dump se actualice, se audita
   el helper contra él.
4. **Código que corre en OTRO motor se prueba contra el motor real**: un script
   Lua de Redis, SQL crudo, una función o trigger de la base, un shell
   embebido. Un fake cuyo `eval`/`execute` devuelve lo esperado solo prueba al
   fake. Detector para el code-reviewer: `grep -rn "def eval(\|def execute("`
   en los fakes de tests — cada hit nombra el test gemelo que corre contra el
   motor real (contenedor del compose), o es IMPORTANT.
5. **LÍMITE ASUMIDO**: una base en memoria no es la de producción (tipos,
   collations, defaults, ENUM estricto). Esta regla no cubre esa clase de
   defectos; el cierre real es correr la suite contra el motor del compose.
