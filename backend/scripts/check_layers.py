"""Read-only AST dependency guard. Relative/from imports and literal dynamic imports are resolved."""
import argparse
import ast
import importlib.util
from pathlib import Path

DB_LIBS = {"sqlalchemy", "pymysql", "sqlite3", "psycopg", "alembic"}


def layer(module):
    for name in ("api", "core", "models", "data"):
        if module == "app." + name or module.startswith("app." + name + "."):
            return name
    for name in ("strategy", "control", "device", "catalog"):
        if module == "app.services." + name or module.startswith("app.services." + name + "."):
            return name
    return None


def is_port(module):
    return module == "app.data.ports" or module.startswith("app.data.ports.")


def violation(source, target):
    if source == "app.core.composition" or source == "app.main":
        return None
    src, dst = layer(source), layer(target)
    if target == "app.core.composition" or target.startswith("app.core.composition."):
        return "业务模块不得反向依赖装配模块"
    if target.split(".")[0] in DB_LIBS and src != "data":
        return "数据库/ORM 仅允许在 data 内导入"
    if not src or not dst:
        return None
    allowed = {
        "api": {"api", "strategy", "catalog", "core", "models", "data"},
        "strategy": {"strategy", "control", "core", "models", "data"},
        "control": {"control", "device", "core", "models", "data"},
        "catalog": {"catalog", "core", "models", "data"},
        "device": {"device", "core", "models"},
        "data": {"data", "core", "models"},
        "models": {"models"},
        "core": {"core", "models"},
    }
    if dst not in allowed[src]:
        return f"禁止 {src} → {dst}"
    if dst == "data" and src in {"api", "strategy", "control", "catalog"} and not is_port(target):
        return "只允许依赖 data.ports 协议，禁止具体 Repository/ORM"
    if source.startswith("app.data.ports") and target.startswith("app.data") and not is_port(target):
        return "Repository 协议不得依赖持久化实现"
    return None


def imports(tree, module, is_package):
    package = module if is_package else module.rpartition(".")[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            name = node.module or ""
            if node.level:
                try:
                    name = importlib.util.resolve_name("." * node.level + name, package)
                except (ImportError, ValueError):
                    yield node.lineno, "INVALID_RELATIVE_IMPORT"
                    continue
            if any(alias.name == "*" for alias in node.names):
                yield node.lineno, "WILDCARD_IMPORT"
            # Include aliases so 'from app import data' cannot hide the layer.
            for alias in node.names:
                yield node.lineno, name + "." + alias.name
        elif isinstance(node, ast.Call):
            dynamic = ((isinstance(node.func, ast.Name) and node.func.id == "__import__")
                       or (isinstance(node.func, ast.Attribute) and node.func.attr == "import_module"))
            if dynamic:
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    yield node.lineno, node.args[0].value
                else:
                    yield node.lineno, "DYNAMIC_IMPORT"


def check(root):
    problems = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        parts = list(relative.with_suffix("").parts)
        is_package = parts[-1] == "__init__"
        if is_package:
            parts.pop()
        module = ".".join(["app", *parts])
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        except SyntaxError as exc:
            problems.append(f"{path}:{exc.lineno}: Python 语法错误")
            continue
        for line, target in imports(tree, module, is_package):
            reason = ("不允许无法静态审计的 import" if target in
                      {"DYNAMIC_IMPORT", "WILDCARD_IMPORT", "INVALID_RELATIVE_IMPORT"}
                      else violation(module, target))
            if reason:
                problems.append(f"{path}:{line}: {module} -> {target}: {reason}")
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1] / "app")
    args = parser.parse_args()
    if not args.root.is_dir():
        parser.error("检查根目录不存在")
    problems = check(args.root)
    for problem in problems:
        print(problem)
    if problems:
        return 1
    print("Layer check passed (AST only; responsibility review still required).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
