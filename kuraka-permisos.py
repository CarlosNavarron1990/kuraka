#!/usr/bin/env python3
"""kuraka-permisos — the permission prompts of a relay session, answered by the user (0 tokens).

A relay session runs with nobody at its screen (`claude -p`). What its allow
list covers runs; what its deny list names is refused; everything in between —
an edit under `.claude/` (a "sensitive file" no allow rule unlocks), a command
outside the list — would be refused too. This MCP server is the session's
`--permission-prompt-tool`: each such request is written to

    .claude/directo/<REQ>.permisos/<id>.json

and the call WAITS until a `<id>.respuesta.json` appears beside it — written by
the Kuraka panel's buttons or by `kuraka-relevo.py --aprobar|--rechazar <id>`.
With no answer before the timeout the request is refused, with a message that
tells the session to leave the change for the close.

Verified 2026-11-30 with `claude -p --permission-prompt-tool`: a sensitive
`.claude/project/...` edit reaches the tool and is applied when it allows.

Usage (the relay wires it; not run by hand):
    kuraka-permisos.py <root> --req REQ [--espera 1800]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

TOOL = "aprobar"
POLL = 1.5


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def folder(root: Path, req: str) -> Path:
    return root / ".claude" / "directo" / f"{req}.permisos"


def summary(tool: str, inp: dict) -> str:
    """One line a person can decide on."""
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return f"{tool} {inp.get('file_path') or inp.get('notebook_path') or ''}"
    if tool == "Bash":
        return f"Bash: {str(inp.get('command') or '')[:300]}"
    return f"{tool} {json.dumps(inp, ensure_ascii=False)[:300]}"


def detail(tool: str, inp: dict) -> str:
    if tool == "Edit":
        return f"- {str(inp.get('old_string', ''))[:600]}\n+ {str(inp.get('new_string', ''))[:600]}"
    if tool == "Write":
        return str(inp.get("content", ""))[:900]
    return ""


def ask(root: Path, req: str, tool: str, inp: dict, wait: float) -> dict:
    d = folder(root, req)
    d.mkdir(parents=True, exist_ok=True)
    pid = datetime.now().strftime("%H%M%S") + f"-{os.getpid() % 1000:03d}{int(time.time() * 1000) % 1000:03d}"
    req_p, ans_p = d / f"{pid}.json", d / f"{pid}.respuesta.json"
    row = {"id": pid, "req": req, "estado": "pendiente", "herramienta": tool, "resumen": summary(tool, inp),
           "detalle": detail(tool, inp), "pedido_en": now(), "espera_s": int(wait)}
    req_p.write_text(json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    deadline = time.time() + wait
    while time.time() < deadline:
        if ans_p.is_file():
            try:
                ans = json.loads(ans_p.read_text(encoding="utf-8"))
            except Exception:
                time.sleep(POLL)
                continue
            ok = ans.get("decision") == "aprobar"
            row.update(estado="aprobado" if ok else "rechazado", respondido_en=now(), nota=ans.get("nota", ""))
            req_p.write_text(json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            if ok:
                return {"behavior": "allow", "updatedInput": inp}
            return {"behavior": "deny", "message": "El usuario rechazó el permiso"
                    + (f": {ans['nota']}" if ans.get("nota") else "")
                    + ". No lo intentes de otra forma; si el cambio hace falta, dejalo en `## Para aplicar al cerrar`."}
        time.sleep(POLL)
    row.update(estado="vencido", respondido_en=now())
    req_p.write_text(json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"behavior": "deny", "message": f"Nadie respondió el permiso en {int(wait // 60)} min. Dejá el cambio exacto "
            "en `## Para aplicar al cerrar` del REQ y seguí con lo demás."}


class Server:
    def __init__(self, root: Path, req: str, wait: float) -> None:
        self.root, self.req, self.wait = root, req, wait
        self.lock = threading.Lock()

    def send(self, msg: dict) -> None:
        with self.lock:
            sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    def call(self, mid, args: dict) -> None:
        tool = str(args.get("tool_name") or "")
        inp = args.get("input") if isinstance(args.get("input"), dict) else {}
        try:
            verdict = ask(self.root, self.req, tool, inp, self.wait)
        except Exception as e:  # noqa: BLE001 — never leave the session hanging
            verdict = {"behavior": "deny", "message": f"kuraka-permisos falló: {e}"}
        self.send({"jsonrpc": "2.0", "id": mid,
                   "result": {"content": [{"type": "text", "text": json.dumps(verdict, ensure_ascii=False)}]}})

    def serve(self) -> None:
        for line in sys.stdin:
            try:
                m = json.loads(line)
            except Exception:
                continue
            mid, meth = m.get("id"), m.get("method")
            if meth == "initialize":
                self.send({"jsonrpc": "2.0", "id": mid, "result": {
                    "protocolVersion": (m.get("params") or {}).get("protocolVersion", "2024-11-05"),
                    "capabilities": {"tools": {}}, "serverInfo": {"name": "kuraka-permisos", "version": "1"}}})
            elif meth == "tools/list":
                self.send({"jsonrpc": "2.0", "id": mid, "result": {"tools": [{
                    "name": TOOL, "description": "Pide al usuario que apruebe un permiso de la sesión de relevo",
                    "inputSchema": {"type": "object", "properties": {
                        "tool_name": {"type": "string"}, "input": {"type": "object"}, "tool_use_id": {"type": "string"}},
                        "required": ["tool_name", "input"]}}]}})
            elif meth == "tools/call":
                threading.Thread(target=self.call, args=(mid, (m.get("params") or {}).get("arguments") or {}),
                                 daemon=True).start()
            elif mid is not None:
                self.send({"jsonrpc": "2.0", "id": mid, "result": {}})


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(prog="kuraka-permisos", description=__doc__.split("\n\n")[0])
    ap.add_argument("root")
    ap.add_argument("--req", required=True)
    ap.add_argument("--espera", type=float, default=1800, help="segundos que un pedido espera respuesta")
    a = ap.parse_args(argv)
    Server(Path(a.root).expanduser().resolve(), a.req, a.espera).serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
