"""Static boundary checks for the modular monolith package."""
import ast
from pathlib import Path


MODULE_ROOT = Path(__file__).resolve().parents[1] / "backend" / "app" / "modules"
MODULES = {"identity_org", "product_policy", "los", "audit", "notification", "masters", "integration_adapter", "documents", "insurance", "lms"}
REQUIRED_DIRECTORIES = {
    "api", "services", "repositories", "models", "schemas", "events", "tests", "migrations",
}


def _module_imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, set()
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module, {alias.name for alias in node.names}


def test_every_bounded_context_has_expected_structure_and_public_interface():
    for module in MODULES:
        root = MODULE_ROOT / module
        assert root.is_dir(), f"Missing module directory: {root}"
        assert (root / "public.py").is_file(), f"Missing public.py for {module}"
        for directory in REQUIRED_DIRECTORIES:
            assert (root / directory).is_dir(), f"Missing {module}/{directory}/"
        assert (root / "migrations" / "versions").is_dir(), f"Missing {module} migration versions folder"


def test_modules_import_other_modules_only_through_public_interfaces():
    violations = []
    exports = {}
    for module in MODULES:
        public_file = MODULE_ROOT / module / "public.py"
        tree = ast.parse(public_file.read_text(encoding="utf-8"), filename=str(public_file))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "__all__" for target in node.targets
            ):
                try:
                    exports[module] = set(ast.literal_eval(node.value))
                except (ValueError, TypeError):
                    exports[module] = set()
                break
        else:
            exports[module] = set()

    for path in MODULE_ROOT.rglob("*.py"):
        relative = path.relative_to(MODULE_ROOT)
        # Tests may import an implementation module directly to exercise it.
        # This boundary applies to runtime module dependencies, not test helpers.
        if "tests" in relative.parts:
            continue
        source_module = relative.parts[0]
        if source_module not in MODULES:
            continue
        for imported, fromlist in _module_imports(path):
            segments = imported.split(".")
            if segments[:2] == ["app", "modules"]:
                target = segments[2] if len(segments) > 2 else None
            elif segments[:3] == ["backend", "app", "modules"]:
                target = segments[3] if len(segments) > 3 else None
            else:
                continue
            if target not in MODULES or target == source_module:
                continue
            imports_public = segments[-1] == "public" or (len(segments) == 3 and fromlist == {"public"})
            if not imports_public:
                violations.append(f"{path.relative_to(MODULE_ROOT)} imports {imported}")
            elif segments[-1] == "public" and fromlist and not fromlist.issubset(exports[target]):
                hidden = sorted(fromlist - exports[target])
                violations.append(
                    f"{path.relative_to(MODULE_ROOT)} imports non-exported names from "
                    f"{target}.public: {', '.join(hidden)}"
                )
    assert not violations, "Cross-module imports must use public.py:\n" + "\n".join(violations)
