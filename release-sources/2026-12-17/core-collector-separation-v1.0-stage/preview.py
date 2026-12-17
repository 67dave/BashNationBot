"""Read-only live source compatibility check; creates optional candidate, never installs."""
import argparse
import ast
import hashlib
import json
from pathlib import Path

BASELINE = json.loads(Path(__file__).with_name("BASELINE.json").read_text())
APP = Path("/opt/bash-nation-bot")

def digest(node):
    return hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()

def validate(source):
    tree = ast.parse(source)
    for name, expected in BASELINE["bot_functions"].items():
        matches = [n for n in tree.body
                   if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
        if len(matches) != 1 or digest(matches[0]) != expected:
            raise ValueError("Deployed startup function differs: " + name)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
             and n.func.value.id == "tracking" and n.func.attr in ("collect_wars", "collect_players")]
    if sorted(n.func.attr for n in calls) != ["collect_players", "collect_wars"]:
        raise ValueError("Unexpected collection call sites")
    # Refuse additional start sites for the two loop objects.
    starts = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
              and isinstance(n.func, ast.Attribute) and n.func.attr == "start"
              and isinstance(n.func.value, ast.Name)
              and n.func.value.id in ("war_tracker", "player_tracker")]
    if sorted(n.func.value.id for n in starts) != ["player_tracker", "war_tracker"]:
        raise ValueError("Unexpected collector start sites")
    return tree

def candidate(source):
    tree = validate(source)
    node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef)
                and n.name == "start_tracking")
    first = node.body[0]
    lines = source.splitlines(keepends=True)
    indent = " " * first.col_offset
    guard = (indent + 'if os.path.lexists("/etc/bnsn-core-collectors.external"):\n'
             + indent + '    logging.info("Core owns home-clan collection; Discord collectors disabled")\n'
             + indent + '    return\n')
    patched = "".join(lines[:first.lineno-1] + [guard] + lines[first.lineno-1:])
    compile(patched, "bot.candidate.py", "exec")
    return patched

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", type=Path, default=APP)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    for name, expected in BASELINE["collector_dependencies"].items():
        actual = hashlib.sha256((args.app / name).read_bytes()).hexdigest()
        if actual != expected:
            raise SystemExit("STOP: deployed dependency differs: " + name)
    source = (args.app / "bot.py").read_text()
    patched = candidate(source)
    with args.output.open("x") as f:
        f.write(patched)
    print("Live dependency hashes and startup AST: PASS")
    print("Private candidate written:", args.output)
    print("No live files changed; no modules imported")

if __name__ == "__main__":
    main()
