"""Finds every sentence the Conversations services and API modules raise to the browser (AST, no import needed)."""
import ast
import csv
import glob
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent"
RAISED = {"ValidationFailed", "PermissionDenied", "ChannelError", "ChannelNotAvailable", "InvalidToken", "QuotaExceeded",
          "NotFound", "SalesAgentError", "ChannelUnavailable"}
# Constants that hold a shown sentence (found by name, in any Conversations module)
CONSTANTS = {"DENIED", "RECONNECT", "NO_ACCOUNT", "NOT_WHATSAPP", "UNIFORM_MESSAGE", "OFF_TEXT", "NOT_FOUND"}


def files():
    return sorted(glob.glob(str(ROOT / "conversations" / "**" / "*.py"), recursive=True)
                  + glob.glob(str(ROOT / "api_v1_conversations*.py")))


def bangla_rows():
    rows = {}
    for name in ("bn.csv", "conv_ca1_bn.csv", "conv_qa1_bn.csv"):
        with open(ROOT / "translations" / name, encoding="utf-8", newline="") as fh:
            for r in csv.reader(fh):
                if len(r) >= 2 and r[1].strip():
                    rows[r[0]] = r[1]
    return rows


def constants():
    found = {}
    for p in files():
        for n in ast.parse(pathlib.Path(p).read_text(encoding="utf-8")).body:
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
                    and n.targets[0].id in CONSTANTS and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                found[n.targets[0].id] = n.value.value
    return found


def raised_sentences():
    """(file, line, sentence-or-template) for every raised message that is a literal, a Msg template or a known constant;
    and (file, line, source) in ``bad`` for an f-string raised directly (it cannot be translated whole)."""
    consts, good, bad = constants(), [], []
    for p in files():
        for n in ast.walk(ast.parse(pathlib.Path(p).read_text(encoding="utf-8"))):
            if not (isinstance(n, ast.Call) and n.args):
                continue
            f = n.func
            name = f.id if isinstance(f, ast.Name) else getattr(f, "attr", None)
            if name not in RAISED:
                continue
            a = n.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                good.append((p, n.lineno, a.value))
            elif isinstance(a, ast.JoinedStr):
                bad.append((p, n.lineno, ast.unparse(a)[:80]))
            elif isinstance(a, ast.Call) and getattr(a.func, "id", None) == "Msg" and a.args \
                    and isinstance(a.args[0], ast.Constant):
                good.append((p, n.lineno, a.args[0].value))
            else:
                leaf = a.id if isinstance(a, ast.Name) else getattr(a, "attr", None)
                if leaf in consts:
                    good.append((p, n.lineno, consts[leaf]))
    for name, text in consts.items():
        good.append(("constant " + name, 0, text))
    return good, bad
