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
import importlib.util
import json
import os
import re
import shlex
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

TOOL = "aprobar"
POLL = 1.5
HERE = Path(__file__).resolve().parent

# ---------- what needs no human ----------
#
# Claude Code matches an allow rule against the WHOLE command, so `cd X && pytest
# … > log 2>&1; echo "exit=$?"` — how a session writes almost every command —
# matches none and reaches this tool. In editorial C20b that was 15 requests,
# all routine, 139 minutes waiting for a click. The rule here: a compound command
# whose every part is already allowed, and none denied, is allowed; the person is
# asked only for what no list settles (an edit under `.claude/`, an unknown command,
# a command substitution that could hide one).

SYSTEM_BIN = re.compile(r"^/(usr/(local/)?)?s?bin/[\w.+-]+$|^/opt/homebrew/bin/[\w.+-]+$")
KEYWORDS = {"then", "do", "else", "elif", "if", "while", "until", "time", "!", "{", "("}
CLOSERS = {"fi", "done", "esac", "}", ")"}
REDIR = re.compile(r"^\d*(>>?|<<?|&>>?|>&|<&)(.*)$")


def _relay_lists(root: Path) -> "tuple[list[str], list[str]]":
    spec = importlib.util.spec_from_file_location("kuraka_relevo_p", HERE / "kuraka-relevo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    perms = mod.permissions(root)["permissions"]
    return perms["allow"], perms["deny"]


HEREDOC = re.compile(r"<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")


def segments(cmd: str) -> "list[str] | None":
    """Split a shell command at && || ; | & and newlines outside quotes.
    None when it holds something a list cannot judge: $( … ) or backticks.
    A heredoc's body is DATA for the command that reads it, not commands: editorial C21 asked the user for
    every `cat > f <<'EOF' … EOF`, because each line of the body was read as an unknown command."""
    out, cur, q, k = [], [], "", 0
    pending: "list[tuple[str, bool, bool]]" = []  # (delimiter, <<-, quoted) of the heredocs opened on this line
    while k < len(cmd):
        c = cmd[k]
        if not q and c == "<" and cmd.startswith("<<", k) and not cmd.startswith("<<<", k):
            m = HEREDOC.match(cmd, k)
            if m:
                pending.append((m.group(3), m.group(1) == "-", bool(m.group(2))))
                cur.append(m.group(0)); k = m.end(); continue
        if not q and c == "\n" and pending:
            out.append("".join(cur)); cur = []
            k += 1
            for delim, dash, quoted in pending:  # skip each body up to its delimiter line
                while k <= len(cmd):
                    end = cmd.find("\n", k)
                    line = cmd[k:] if end < 0 else cmd[k:end]
                    k = len(cmd) + 1 if end < 0 else end + 1
                    if (line.lstrip("\t") if dash else line) == delim:
                        break
                    if not quoted and ("$(" in line or "`" in line):
                        return None              # an unquoted heredoc RUNS its command substitutions
            pending = []
            continue
        if q:
            if c == "\\" and q == '"' and k + 1 < len(cmd):
                cur.append(cmd[k:k + 2]); k += 2; continue
            if c == q:
                q = ""
            elif q == '"' and (c == "`" or cmd.startswith("$(", k)):
                return None
            cur.append(c); k += 1; continue
        if c in "'\"":
            q = c; cur.append(c); k += 1; continue
        if c == "`" or cmd.startswith("$(", k):
            return None
        two = cmd[k:k + 2]
        if two in ("&&", "||"):
            out.append("".join(cur)); cur = []; k += 2; continue
        if c in ";|\n" or (c == "&" and not cmd[k - 1:k] in (">", "<") and cmd[k + 1:k + 2] != ">"):
            out.append("".join(cur)); cur = []; k += 1; continue
        cur.append(c); k += 1
    out.append("".join(cur))
    return [x.strip() for x in out if x.strip()]


def _words(seg: str) -> "tuple[str, list[str]] | None":
    """The command a segment runs (keywords, VAR=… and redirections removed) and the
    files it redirects to. None when it cannot be read."""
    try:
        toks = shlex.split(seg, posix=True)
    except ValueError:
        return None
    while toks and (toks[0] in KEYWORDS or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0])):
        toks = toks[1:]
    if not toks or toks[0] in CLOSERS:
        return "", []
    if SYSTEM_BIN.match(toks[0]):
        toks[0] = toks[0].rsplit("/", 1)[1]    # /usr/bin/find is `find` for the lists (guai-azure GUAI-3964: 5 of 7 asks)
    if toks[0] in ("for", "case", "select"):
        return "", []                          # the loop header runs nothing
    words, targets, skip = [], [], False
    for t in toks:
        if skip:
            targets.append(t); skip = False; continue
        m = REDIR.match(t)
        if m:
            rest = m.group(2)
            if rest and not rest.startswith("&"):
                targets.append(rest)
            elif not rest:
                skip = True
            continue
        if t in CLOSERS:
            continue
        words.append(t)
    return " ".join(words), targets


def _rule_hits(cmd: str, rules: "list[str]") -> bool:
    for r in rules:
        m = re.match(r"^Bash\((.*)\)$", r)
        if not m:
            continue
        pat = m.group(1)
        if pat.endswith(":*"):
            pre = pat[:-2]
            if cmd == pre or cmd.startswith(pre + " "):
                return True
        elif pat.endswith("*"):
            if cmd.startswith(pat[:-1]):
                return True
        elif cmd == pat:
            return True
    return False


# Commands that change files, approved here — never in the session's allow list, which Claude Code applies
# before this tool sees the command — only when no argument reaches `.claude/` (outside project/tools) and,
# for rm, nothing is recursive.
FILE_CMDS = ("cp", "mv", "rm", "sed", "tee", "touch", "mkdir", "ln")


def _file_cmd_ok(cmd: str) -> bool:
    try:
        words = shlex.split(cmd)
    except ValueError:
        return False
    if not words or words[0] not in FILE_CMDS:
        return False
    if words[0] == "rm" and any(w.startswith("-") and ("r" in w or "R" in w) for w in words[1:]):
        return False
    if words[0] == "sed" and not any(w.startswith("-i") for w in words[1:]) and "-n" not in words:
        return False
    return not any(".claude/" in w and ".claude/project/tools/" not in w for w in words[1:])


def auto_decision(root: Path, tool: str, inp: dict, allow: "list[str]", deny: "list[str]") -> "dict | None":
    """allow / deny without asking, or None to ask the person."""
    if tool != "Bash":
        return None                            # an edit that reached here is under .claude/: ask
    segs = segments(str(inp.get("command") or ""))
    if not segs:
        return None
    for seg in segs:
        w = _words(seg)
        if w is None:
            return None
        cmd, targets = w
        if not cmd:
            continue
        if cmd.startswith("$") or _rule_hits(cmd, deny):
            return None if not _rule_hits(cmd, deny) else {
                "behavior": "deny", "message": f"`{cmd[:80]}` está prohibido en el relevo."}
        if not _rule_hits(cmd, allow) and not _file_cmd_ok(cmd):
            return None
        if any(".claude/" in t and ".claude/project/tools/" not in t for t in targets):
            return None                        # writing into .claude/ through a redirection: ask
    return {"behavior": "allow", "updatedInput": inp}


# ---------- "aprobar siempre": the person teaches the project's list ----------
TWO_WORD = {"git", "docker", "npm", "npx", "pnpm", "yarn", "kubectl", "gh", "az", "terraform", "pip", "pip3", "uv",
            "poetry", "make", "rtk", "brew", "dotnet", "go", "cargo"}


def learned_path(root: Path) -> Path:
    """The project's own list, taught by «aprobar siempre» (personal: .claude/directo/ is not versioned)."""
    return root / ".claude" / "directo" / "permitir.json"


def learn(root: Path, cmd: str, allow: "list[str]", deny: "list[str]") -> "list[str]":
    """Rules for the parts of `cmd` no list covered, added to the project's taught list. A denied part is never
    learned (the deny list wins anyway); an edit or a `$( )` cannot be generalised and teaches nothing."""
    segs = segments(cmd) or []
    new = []
    for seg in segs:
        w = _words(seg)
        if not w or not w[0]:
            continue
        words = w[0].split()
        if _rule_hits(w[0], allow) or _rule_hits(w[0], deny) or _file_cmd_ok(w[0]):
            continue
        head = " ".join(words[:2]) if words[0] in TWO_WORD and len(words) > 1 else words[0]
        rule = f"Bash({head}:*)"
        if rule not in new:
            new.append(rule)
    if new:
        p = learned_path(root)
        try:
            have = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else []
        except Exception:
            have = []
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(sorted(set(have) | set(new)), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return new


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
            if ok and ans.get("siempre") and tool == "Bash":
                try:
                    row["aprendido"] = learn(root, str(inp.get("command") or ""), *_relay_lists(root))
                except Exception as e:  # noqa: BLE001 — the approval stands even if the lesson fails
                    row["aprendido_error"] = str(e)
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
        self.lists: "tuple[list[str], list[str]] | None" = None

    def send(self, msg: dict) -> None:
        with self.lock:
            sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    def call(self, mid, args: dict) -> None:
        tool = str(args.get("tool_name") or "")
        inp = args.get("input") if isinstance(args.get("input"), dict) else {}
        try:
            # re-read every call: «aprobar siempre» teaches the list while the session runs
            self.lists = _relay_lists(self.root)
            verdict = auto_decision(self.root, tool, inp, *self.lists)
            if verdict is not None:
                d = folder(self.root, self.req)
                d.mkdir(parents=True, exist_ok=True)
                with (d / "auto.jsonl").open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"at": now(), "decision": verdict["behavior"], "resumen": summary(tool, inp)},
                                        ensure_ascii=False) + "\n")
            else:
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
