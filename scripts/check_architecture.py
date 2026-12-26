"""Check Django package boundaries without loading Django settings or user data."""

import ast
from graphlib import CycleError, TopologicalSorter
from collections import defaultdict
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
registry = run_path(str(ROOT / "config/products.py"))
directories = {
    **registry["APP_DIRECTORIES"],
    "shared.authentication": "shared/authentication",
    "shared.permissions": "shared/permissions",
    **{p: p for p in ("config", "infrastructure", "SparkService", "common")},
}
apps = set(directories)


def module_name(name):
    if name.startswith("shared."):
        return ".".join(name.split(".")[:2])
    return name.partition(".")[0]


def imports(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield module_name(alias.name), node.lineno
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            if node.module == "shared":
                for alias in node.names:
                    yield f"shared.{alias.name}", node.lineno
            else:
                yield module_name(node.module), node.lineno


def dependencies():
    edges = defaultdict(list)
    for app in sorted(apps):
        for file in sorted((ROOT / directories[app]).rglob("*.py")):
            relative = file.relative_to(ROOT)
            if any(
                name.startswith("test")
                or name in {"migrations", "management", "__pycache__"}
                for name in relative.parts
            ):
                continue
            for target, line in imports(file):
                if target == "products" or (
                    target.startswith("shared.") and target not in apps
                ):
                    raise SystemExit(
                        f"{relative}:{line}: use the original Django app name for {target}"
                    )
                if target in apps and app != target:
                    edges[app, target].append(f"{relative}:{line}")
    return edges


def validate_graph(edges):
    graph = TopologicalSorter()
    for source, target in edges:
        graph.add(target, source)
    try:
        tuple(graph.static_order())
    except CycleError as exc:
        cycle = exc.args[1]
        sites = [edges[a, b][0] for a, b in zip(cycle, cycle[1:])]
        raise ValueError(
            f"Import cycle: {' -> '.join(cycle)} ({', '.join(sites)})"
        ) from exc


def main():
    edges = dependencies()
    pairs = sorted((a, b) for a, b in edges if a < b and (b, a) in edges)
    print(
        f"{len(apps)} packages, {len(edges)} direct dependencies, {len(pairs)} reciprocal pairs"
    )
    for a, b in pairs:
        print(f"{a} <> {b}    {edges[a, b][0]}    {edges[b, a][0]}")
    errors = []
    try:
        validate_graph(edges)
    except ValueError as error:
        errors.append(str(error))
    for (source, target), sites in edges.items():
        if (
            source in {"common", "infrastructure"}
            and target not in {"common", "infrastructure"}
        ) or (target == "backoffice" and source not in {"SparkService", "config"}):
            errors.append(f"{source} -> {target}: {sites}")
    shared = (registry["SHARED_LABELS"] - {"backoffice"}) | {
        "shared.authentication",
        "shared.permissions",
    }
    health = registry["HEALTH_LABELS"]
    travel = registry["TRAVEL_LABELS"]
    for (source, target), sites in edges.items():
        if (
            (source in shared and target in health | travel)
            or (source in health and target in travel)
            or (source in travel and target in health)
        ):
            errors.append(f"Product boundary violation {source} -> {target}: {sites}")
    for area in ("HEALTH_LABELS", "TRAVEL_LABELS", "SHARED_LABELS"):
        for label in registry[area]:
            if label not in apps or not (ROOT / directories[label]).is_dir():
                errors.append(f"Missing application {label}")
    for package in registry["PACKAGE_ROOTS"]:
        if not (ROOT / package).is_dir():
            errors.append(f"Missing release directory {package}")
    for project in ("admin", "chat", "open", "public"):
        if not (ROOT / "web" / project / "package.json").is_file():
            errors.append(f"Missing web/{project}/package.json")
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    main()
