# kuraka-panel

Mod de Claude Code (solo terminal y app de escritorio de Claude Code) que muestra el ciclo Kuraka Directo mientras
corre: la sesión principal y su contexto, las sesiones del relevo con el contexto de cada una contra el corte
de 300K, los gates, los informes de revisión y lo que el ciclo necesita del usuario. Agrega una fila sobre el
prompt mientras hay un ciclo abierto y el comando `/kuraka-panel`.

Solo **lee** los archivos que Kuraka ya escribe (`.claude/directo/`, `checkpoints/PREFLIGHT|GATES`, el historial
del relevo, el documento del REQ, `reviews/`, `USO.json`, `ajustes/`) y las conversaciones de Claude de esa
carpeta para medir el contexto. Nunca escribe en el proyecto.

## Instalar

**No hace falta**: `kuraka mount` / `kuraka update` lo declaran en el `.claude/settings.local.json` de cada
proyecto y se carga solo al abrir Claude Code ahí, con cualquier cuenta (aceptando la confianza de la carpeta).
`kuraka update --sin-panel` lo quita de ese proyecto.

Para tenerlo además en todas las carpetas de una cuenta (una vez por cuenta):

```bash
claude plugin marketplace add /Users/xmn/Documents/Agentes/AgentesTrabajos/kuraka/mods
claude plugin install kuraka-panel@kuraka --scope user
```

Se lee directo de esta carpeta: después de editarla, `/reload-plugins` en la sesión. En un proyecto sin ciclo
Directo no muestra nada. La opción **Proyecto** (`/config`) sirve para mirar otro proyecto desde una sesión que
no tiene ciclos; la carpeta de la sesión manda cuando tiene `.claude/directo/`.

## Probar

```bash
claude plugin validate mods/kuraka-panel
claude plugin test mods/kuraka-panel
```
