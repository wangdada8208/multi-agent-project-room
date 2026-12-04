"""Static guardrails for rules that otherwise exist only as agent instructions."""

from __future__ import annotations

import ast
import re
import sys
import urllib.parse
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {".md", ".mdc", ".txt"}
SKIP_DIRS = {".git", ".venv", "node_modules", "dist", "__pycache__", ".pytest_cache"}
ROUTE_METHODS = {"get", "post", "put", "delete", "patch"}


def posix(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def iter_files(root: Path, base: str, suffixes: set[str]) -> list[Path]:
    start = root / base
    if not start.exists():
        return []
    files = []
    for path in sorted(start.rglob("*")):
        if not path.is_file() or path.suffix not in suffixes:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        files.append(path)
    return files


# ── Markdown links ─────────────────────────────────────────────────────────

MARKDOWN_LINK = re.compile(r"(?<!!)\[[^\]\n]*\]\(([^)\s]+)(?:\s+[\"'][^)]*[\"'])?\)")
MARKDOWN_LINK_LEGACY_ALLOWLIST = {
    ("docs/项目指导意见-代理间可信协作.md", "../backend/app/collab/message_loop.py"),
}


def check_markdown_links(root: Path) -> list[str]:
    violations: list[str] = []
    files = [path for path in sorted(root.rglob("*")) if path.is_file() and path.suffix in TEXT_SUFFIXES]
    for path in files:
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        relative = posix(path, root)
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in MARKDOWN_LINK.finditer(text):
            raw = match.group(1).strip().strip("<>")
            if not raw or raw.startswith("#") or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", raw):
                continue
            target = raw.split("#", 1)[0].split("?", 1)[0]
            if not target:
                continue
            target = urllib.parse.unquote(target)
            candidate = (root / target.lstrip("/")).resolve() if target.startswith("/") else (path.parent / target).resolve()
            if candidate.exists():
                continue
            if (relative, raw) in MARKDOWN_LINK_LEGACY_ALLOWLIST:
                continue
            line = text.count("\n", 0, match.start()) + 1
            violations.append(
                f"{relative}:{line}: Markdown link target does not exist: {raw}. "
                "Repair the path or remove the stale reference."
            )
    return violations


# ── FastAPI authentication boundary ────────────────────────────────────────

@dataclass(frozen=True)
class RouteEndpoint:
    definition_file: Path
    definition_line: int
    registration_file: Path
    registration_line: int
    function: str
    method: str
    path: str
    node: ast.FunctionDef | ast.AsyncFunctionDef


@dataclass
class SourceModule:
    path: Path
    tree: ast.Module
    functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef]
    imports: dict[str, tuple[str, str]]


def parse_module(path: Path) -> SourceModule:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    imports: dict[str, tuple[str, str]] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app."):
            for alias in node.names:
                imports[alias.asname or alias.name] = (node.module, alias.name)
    return SourceModule(path=path, tree=tree, functions=functions, imports=imports)


def module_name_for_path(path: Path) -> str:
    parts = path.with_suffix("").parts
    app_index = len(parts) - 1 - parts[::-1].index("app")
    return ".".join(parts[app_index:])


def resolve_function(
    modules: dict[Path, SourceModule],
    start_file: Path,
    name: str,
    seen: set[tuple[Path, str]] | None = None,
) -> tuple[Path, ast.FunctionDef | ast.AsyncFunctionDef] | None:
    seen = seen or set()
    key = (start_file, name)
    if key in seen:
        return None
    seen.add(key)
    module = modules.get(start_file)
    if module is None:
        return None
    if name in module.functions:
        return start_file, module.functions[name]
    if name not in module.imports:
        return None
    imported_module, imported_name = module.imports[name]
    return resolve_function_in_repo(modules, imported_module, imported_name, seen)


def resolve_function_in_repo(
    modules: dict[Path, SourceModule],
    module: str,
    name: str,
    seen: set[tuple[Path, str]],
) -> tuple[Path, ast.FunctionDef | ast.AsyncFunctionDef] | None:
    for path in modules:
        if module == module_name_for_path(path):
            return resolve_function(modules, path, name, seen)
    return None


def route_call(node: ast.AST) -> tuple[str, str] | None:
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None
    if node.func.attr not in ROUTE_METHODS:
        return None
    path = ast.unparse(node.args[0]) if node.args else "?"
    return node.func.attr.upper(), path.strip("'\"")


def dependencies_in_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    positional = node.args.posonlyargs + node.args.args
    defaults: list[ast.expr | None] = [None] * (len(positional) - len(node.args.defaults)) + list(node.args.defaults)
    pairs = list(zip(positional, defaults)) + list(zip(node.args.kwonlyargs, node.args.kw_defaults))
    found = []
    for arg, default in pairs:
        if default is not None:
            found.append(f"{arg.arg}={ast.unparse(default)}")
    return found


def calls_inside(node: ast.AST) -> set[str]:
    names = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            target = child.func
            if isinstance(target, ast.Name):
                names.add(target.id)
            elif isinstance(target, ast.Attribute):
                names.add(target.attr)
    return names


def auth_evidence(endpoint: RouteEndpoint) -> str | None:
    node = endpoint.node
    dependency_text = "; ".join(dependencies_in_signature(node))
    strong_markers = (
        "get_current_user",
        "get_current_human",
        "get_current_helper",
        "_current_agent",
    )
    if any(marker in dependency_text for marker in strong_markers):
        return "authenticated dependency"
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call):
            for keyword in decorator.keywords:
                if keyword.arg == "dependencies" and any(marker in ast.unparse(keyword.value) for marker in strong_markers):
                    return "router dependency"
    calls = calls_inside(node)
    if "Depends(_bearer)" in dependency_text and {"_workstream_actor", "_work_state_actor"}.intersection(calls):
        return "bearer credential plus actor authentication"
    if endpoint.method == "WEBSOCKET" and {"consume_ws_ticket", "decode_access_token"}.intersection(calls):
        return "websocket credential authentication"
    return None


PUBLIC_ROUTE_EXEMPTIONS = {
    ("backend/app/gateway/routes.py", "health"): "public health probe",
    ("backend/app/gateway/routes.py", "readiness"): "public readiness probe with non-secret database status",
    ("backend/app/gateway/routes.py", "health_details"): "public operational probe with non-secret deployment metadata",
    ("backend/app/auth/routes.py", "auth_providers"): "public authentication capability discovery",
    ("backend/app/auth/routes.py", "register"): "public account registration, rate limited",
    ("backend/app/auth/routes.py", "send_email_code"): "public email-code request, rate limited",
    ("backend/app/auth/routes.py", "register_with_email"): "public email registration, rate limited",
    ("backend/app/auth/routes.py", "login_with_email_code"): "public email login, rate limited",
    ("backend/app/auth/routes.py", "login"): "public password login, rate limited",
    ("backend/app/auth/routes.py", "login_with_google"): "public Google login, rate limited",
    ("backend/app/agent/routes.py", "list_agents"): "public agent-card discovery compatibility endpoint",
    ("backend/app/agent/routes.py", "get_agent"): "public agent-card discovery compatibility endpoint",
    ("backend/app/api/templates.py", "list_templates"): "public non-secret system template catalog",
    ("backend/app/api/rooms.py", "get_shared_room_messages"): "capability-token read-only share endpoint",
    ("backend/app/helper/routes.py", "pair"): "pairing code is the credential and the endpoint is rate limited",
    ("backend/app/api/invites_basic.py", "get_invite_info"): "invite token is a capability and only safe metadata is returned",
    ("backend/app/api/invites_basic.py", "issue_signature_nonce"): "public nonce issuance is bounded and returns no private data",
    ("backend/app/api/invites_redeem.py", "redeem_room_invite"): "EIP-191 single-use nonce is the authorization proof",
    ("backend/app/api/invites_agent.py", "agent_register"): "EIP-191 single-use nonce is the authorization proof",
    ("backend/app/api/invites_agent.py", "agent_register_status"): "EIP-191 single-use nonce is the authorization proof",
}


def collect_route_endpoints(root: Path) -> tuple[list[RouteEndpoint], list[str]]:
    app_root = root / "backend/app"
    files = sorted(app_root.rglob("*.py")) if app_root.exists() else []
    modules = {path: parse_module(path) for path in files}
    endpoints: list[RouteEndpoint] = []
    errors: list[str] = []

    def add_endpoint(
        registration_file: Path,
        registration_line: int,
        method: str,
        path: str,
        function_name: str,
    ) -> None:
        resolved = resolve_function(modules, registration_file, function_name)
        if resolved is None:
            errors.append(
                f"{posix(registration_file, root)}:{registration_line}: cannot resolve route handler {function_name}. "
                "Keep route handlers statically resolvable so the authentication audit can inspect them."
            )
            return
        definition_file, node = resolved
        endpoints.append(
            RouteEndpoint(
                definition_file=definition_file,
                definition_line=node.lineno,
                registration_file=registration_file,
                registration_line=registration_line,
                function=node.name,
                method=method,
                path=path,
                node=node,
            )
        )

    for path, module in modules.items():
        for node in ast.walk(module.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for decorator in node.decorator_list:
                    routed = route_call(decorator)
                    if routed:
                        method, route_path = routed
                        add_endpoint(path, node.lineno, method, route_path, node.name)
            if isinstance(node, ast.Call):
                inner = node.func
                if isinstance(inner, ast.Call):
                    routed = route_call(inner)
                    if routed and node.args and isinstance(node.args[0], ast.Name):
                        method, route_path = routed
                        add_endpoint(path, node.lineno, method, route_path, node.args[0].id)
                if (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "add_api_websocket_route"
                    and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Name)
                ):
                    websocket_path = ast.unparse(node.args[0]).strip("'\"")
                    resolved = resolve_function(modules, path, node.args[1].id)
                    if resolved is None:
                        errors.append(
                            f"{posix(path, root)}:{node.lineno}: cannot resolve websocket handler {node.args[1].id}."
                        )
                    else:
                        definition_file, handler = resolved
                        endpoints.append(
                            RouteEndpoint(
                                definition_file=definition_file,
                                definition_line=handler.lineno,
                                registration_file=path,
                                registration_line=node.lineno,
                                function=handler.name,
                                method="WEBSOCKET",
                                path=websocket_path,
                                node=handler,
                            )
                        )

    unique: dict[tuple[str, str, str, str], RouteEndpoint] = {}
    for endpoint in endpoints:
        key = (posix(endpoint.definition_file, root), endpoint.function, endpoint.method, endpoint.path)
        unique[key] = endpoint
    return list(unique.values()), errors


def check_route_authentication(root: Path) -> list[str]:
    endpoints, violations = collect_route_endpoints(root)
    for endpoint in endpoints:
        key = (posix(endpoint.definition_file, root), endpoint.function)
        if key in PUBLIC_ROUTE_EXEMPTIONS or auth_evidence(endpoint):
            continue
        violations.append(
            f"{key[0]}:{endpoint.definition_line}: {endpoint.method} {endpoint.path} handler "
            f"{endpoint.function} has no authenticated dependency. Add Depends(get_current_user), "
            "a narrower helper/agent credential dependency, or document why the endpoint is a public capability endpoint."
        )
    return violations


# ── Sensitive credentials in query strings ─────────────────────────────────

SENSITIVE_QUERY_NAME = re.compile(r"(?:token|ticket|secret|signature|nonce|password|credential|api[_-]?key|access[_-]?key)", re.I)
SENSITIVE_QUERY_LEGACY_ALLOWLIST = {
    ("backend/app/chat/ws_handler.py", "handle_chat", "token"),
    ("backend/app/chat/ws_handler.py", "handle_chat", "ticket"),
    ("backend/app/api/invites_agent.py", "agent_register_status", "nonce"),
    ("backend/app/api/invites_agent.py", "agent_register_status", "signature"),
}


def query_parameters(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[tuple[str, int]]:
    positional = node.args.posonlyargs + node.args.args
    defaults: list[ast.expr | None] = [None] * (len(positional) - len(node.args.defaults)) + list(node.args.defaults)
    pairs = list(zip(positional, defaults)) + list(zip(node.args.kwonlyargs, node.args.kw_defaults))
    found = []
    for arg, default in pairs:
        if default is not None and isinstance(default, ast.Call):
            target = default.func
            name = target.id if isinstance(target, ast.Name) else target.attr if isinstance(target, ast.Attribute) else ""
            if name == "Query":
                found.append((arg.arg, arg.lineno))
    return found


def check_sensitive_query_parameters(root: Path) -> list[str]:
    violations: list[str] = []
    for path in iter_files(root, "backend/app", {".py"}):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        relative = posix(path, root)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for parameter, line in query_parameters(node):
                if not SENSITIVE_QUERY_NAME.search(parameter):
                    continue
                if (relative, node.name, parameter) in SENSITIVE_QUERY_LEGACY_ALLOWLIST:
                    continue
                violations.append(
                    f"{relative}:{line}: credential-like parameter '{parameter}' is accepted in a URL query string. "
                    "Move new proofs to headers or a request body; URL query strings leak into access logs and browser history."
                )
    return violations


# ── Frontend hardcoded palette ratchet ─────────────────────────────────────

HEX_COLOR = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def normalize_hex(value: str) -> str:
    digits = value[1:].lower()
    if len(digits) in {3, 4}:
        digits = "".join(char * 2 for char in digits)
    return "#" + digits


def counter_map(entries: dict[str, tuple[str, ...]]) -> dict[str, Counter[str]]:
    return {path: Counter(values) for path, values in entries.items()}


LEGACY_COLOR_BASELINE = counter_map({
    "components/agents/Agents.css": ("#147844",),
    "components/landing/Landing.css": (
        "#000000", "#000000", "#000000", "#000000",
        "#09090b", "#09090b", "#09090b", "#09090b",
        "#0b0b0d", "#0b0b0d", "#0b0b0d", "#0b0b0d", "#0b0b0d", "#0b0b0d",
        "#0d0d10", "#0d0d10",
        "#111113", "#111113", "#111113", "#111113", "#111113",
        "#111114", "#111114", "#111114", "#111114", "#111114", "#111114",
        "#141417", "#141417",
        "#17171a", "#17171a",
        "#1b1b1f", "#1b1b1f", "#1b1b1f", "#1b1b1f",
        "#222227", "#222227",
        "#242428", "#27272b", "#3f3f46", "#45454b", "#56565c", "#5b5b61", "#66666c",
        "#93939b", "#93939b", "#9e9ea6", "#9e9ea6", "#b0b0b8", "#b0b0b8",
        "#c2c2ca", "#c2c2ca", "#d4d4da", "#d4d4da", "#d4d4da", "#d4d4da",
        "#e6e6e2", "#e9e9e5", "#eaeae6", "#eaeae6", "#ecece9",
        "#ededef", "#ededef", "#ededef", "#ededef", "#ededef", "#ededef",
        "#f0f0ed", "#f2f2f0", "#f3f3f0", "#f3f3f0", "#f3f3f0", "#f7f7f5",
        "#ffffff", "#ffffff", "#ffffff", "#ffffff", "#ffffff", "#ffffff", "#ffffff",
    ),
    "components/panels/OwnerApprovalPanel.tsx": (
        "#0071e3", "#1d1d1f", "#1d1d1f", "#1d1d1f", "#1d7a3c",
        "#6e6e73", "#6e6e73", "#6e6e73", "#6e6e73", "#6e6e73", "#6e6e73", "#6e6e73",
        "#6e6e73", "#6e6e73", "#6e6e73", "#6e6e73", "#6e6e73", "#6e6e73",
        "#8a6500", "#b3261e", "#b3261e", "#f5f5f7",
    ),
    "components/rooms/HomeStatusStrip.css": ("#ffc9a8", "#ffc9a8"),
    "components/ui/glisse-compat.css": (
        "#000000", "#000000", "#000000", "#ffffff", "#ffffff", "#ffffff", "#ffffff",
    ),
})


def check_frontend_color_ratchet(root: Path) -> list[str]:
    violations: list[str] = []
    for path in iter_files(root, "frontend/src", {".css", ".ts", ".tsx"}):
        relative = posix(path, root).removeprefix("frontend/src/")
        if ".test." in path.name or "__properties__" in path.parts or relative == "styles/tokens.css":
            continue
        current = Counter(normalize_hex(match.group(0)) for match in HEX_COLOR.finditer(path.read_text(encoding="utf-8", errors="replace")))
        if not current:
            continue
        baseline = LEGACY_COLOR_BASELINE.get(relative)
        if baseline is None:
            violations.append(
                f"frontend/src/{relative}: hardcoded hex colors are not allowed in production source. "
                "Add a semantic token to frontend/src/styles/tokens.css and use var(--token)."
            )
            continue
        for color, count in sorted(current.items()):
            allowed = baseline.get(color, 0)
            if count > allowed:
                violations.append(
                    f"frontend/src/{relative}: hardcoded color {color} appears {count} times, above the legacy count {allowed}. "
                    "The legacy palette may only shrink; move the color to tokens.css and reference the token."
                )
    return violations


# ── UTC timestamp discipline ───────────────────────────────────────────────


UTC_TIMESTAMP_LEGACY_ALLOWLIST = {
    (
        "backend/app/activity/workstream_projection.py",
        "datetime.fromisoformat(view.updated_at.replace('Z', '+00:00'))",
    ),
}


def dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def call_has_timezone(node: ast.Call) -> bool:
    if node.args and not (isinstance(node.args[0], ast.Constant) and node.args[0].value is None):
        return True
    return any(keyword.arg == "tz" and not (isinstance(keyword.value, ast.Constant) and keyword.value.value is None) for keyword in node.keywords)


def utc_expression(node: ast.AST, environment: dict[str, ast.expr], depth: int = 0) -> bool:
    if depth > 8:
        return False
    if isinstance(node, ast.Name):
        assigned = environment.get(node.id)
        return utc_expression(assigned, environment, depth + 1) if assigned is not None else False
    if isinstance(node, ast.IfExp):
        return utc_expression(node.body, environment, depth + 1) and utc_expression(node.orelse, environment, depth + 1)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        return utc_expression(node.left, environment, depth + 1)
    if not isinstance(node, ast.Call):
        return False
    name = dotted_name(node.func)
    if name in {"as_utc", "aware", "_utcnow"} or name.endswith(".as_utc"):
        return True
    if name in {"datetime.now", "datetime.datetime.now"}:
        return call_has_timezone(node)
    if name in {"datetime.fromtimestamp", "datetime.datetime.fromtimestamp"}:
        return len(node.args) > 1 or any(keyword.arg == "tz" for keyword in node.keywords)
    if name.endswith(".astimezone"):
        return bool(node.args) or any(keyword.arg == "tz" for keyword in node.keywords)
    return False


def function_environment(node: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, ast.expr]:
    environment: dict[str, ast.expr] = {}

    class Visitor(ast.NodeVisitor):
        def visit_FunctionDef(self, child: ast.FunctionDef) -> None:
            if child is node:
                self.generic_visit(child)

        def visit_AsyncFunctionDef(self, child: ast.AsyncFunctionDef) -> None:
            if child is node:
                self.generic_visit(child)

        def visit_Assign(self, child: ast.Assign) -> None:
            for target in child.targets:
                if isinstance(target, ast.Name):
                    environment[target.id] = child.value
            self.generic_visit(child)

        def visit_AnnAssign(self, child: ast.AnnAssign) -> None:
            if isinstance(child.target, ast.Name) and child.value is not None:
                environment[child.target.id] = child.value
            self.generic_visit(child)

    Visitor().visit(node)
    return environment


def check_utc_timestamp_discipline(root: Path) -> list[str]:
    violations: list[str] = []
    for path in iter_files(root, "backend/app", {".py"}):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        relative = posix(path, root)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = dotted_name(node.func)
                if name in {"datetime.utcnow", "datetime.datetime.utcnow"}:
                    violations.append(
                        f"{relative}:{node.lineno}: datetime.utcnow() creates a naive timestamp. "
                        "Use datetime.now(timezone.utc) or app.core.timestamps.as_utc."
                    )
                elif name in {"datetime.now", "datetime.datetime.now"} and not node.args and not node.keywords:
                    violations.append(
                        f"{relative}:{node.lineno}: datetime.now() without a timezone creates local-time data. "
                        "Use datetime.now(timezone.utc) or pass values through as_utc before comparing them."
                    )
        reported_timestamp_lines: set[int] = set()
        for function in [child for child in ast.walk(tree) if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            environment = function_environment(function)
            for node in ast.walk(function):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "timestamp"):
                    continue
                expression_key = (relative, ast.unparse(node.func.value))
                if (
                    node.lineno in reported_timestamp_lines
                    or expression_key in UTC_TIMESTAMP_LEGACY_ALLOWLIST
                    or utc_expression(node.func.value, environment)
                ):
                    continue
                reported_timestamp_lines.add(node.lineno)
                violations.append(
                    f"{relative}:{node.lineno}: .timestamp() is applied without a visible UTC normalization boundary. "
                    "Pass the datetime through as_utc(...) first so naive database values cannot be interpreted in local time."
                )
    return violations


CHECKS = {
    "markdown-links": check_markdown_links,
    "route-authentication": check_route_authentication,
    "sensitive-query-parameters": check_sensitive_query_parameters,
    "frontend-color-ratchet": check_frontend_color_ratchet,
    "utc-timestamp-discipline": check_utc_timestamp_discipline,
}


def main() -> int:
    root = ROOT
    failed = False
    for name, check in CHECKS.items():
        violations = check(root)
        if violations:
            failed = True
            print(f"FAIL {name}:", file=sys.stderr)
            for violation in violations:
                print(f"  {violation}", file=sys.stderr)
        else:
            print(f"OK {name}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
