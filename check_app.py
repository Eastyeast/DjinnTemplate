#!/usr/bin/env python3
"""Validate a .djinn archive without running its code; optional trusted startup test."""
import argparse
import ast
import inspect
import json
import re
import shlex
import shutil
import tempfile
from pathlib import Path
import subprocess
import sys
import zipfile


CATEGORIES = ("Images", "Video", "Audio", "Files", "Everyday", "Downloads", "System", "Games", "Extras")


def category_warnings(info):
    category = info.get("category")
    if category is not None and category not in CATEGORIES:
        return [f"Check category {category!r}. Built-in names: {', '.join(CATEGORIES)}. Use Games for games."]
    return []


# Implementation details of the theme's Tk/CustomTkinter wrappers.
# These attributes are not a public API and may disappear with the active skin.
_PRIVATE_WIDGET_FIELDS = {
    "_persistent_active", "_base_size", "_base_padx", "_base_pady",
    "_base_bold", "_base_fg", "_rest", "_ALLOWED",
}


def private_widget_field(name):
    return name in _PRIVATE_WIDGET_FIELDS or name.startswith("_btn_")


def unrestricted_filetypes(node, assignments, visited=None):
    """Find literal catch-all entries, including simple named filter lists.

    This deliberately does not execute computed expressions. Dynamic pickers
    still need source review and a real chooser test.
    """
    visited = set() if visited is None else visited
    if isinstance(node, ast.Name):
        if node.id in visited:
            return False
        seen = visited | {node.id}
        return any(unrestricted_filetypes(value, assignments, seen)
                   for value in assignments.get(node.id, []))
    if isinstance(node, (ast.Tuple, ast.List)):
        items = node.elts
        if len(items) == 2 and isinstance(items[0], ast.Constant) and isinstance(items[0].value, str):
            label = re.sub(r"[^a-z0-9]", "", items[0].value.casefold())
            if label in {"allfiles", "allfiletypes", "anyfile", "anyfiles"}:
                return True
            patterns = items[1]
            if isinstance(patterns, ast.Constant) and isinstance(patterns.value, str):
                if any(p in ("*", "*.*") for p in patterns.value.split()):
                    return True
            elif isinstance(patterns, (ast.Tuple, ast.List)):
                if any(isinstance(p, ast.Constant) and p.value in ("*", "*.*") for p in patterns.elts):
                    return True
        return any(unrestricted_filetypes(item, assignments, visited) for item in items)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return (unrestricted_filetypes(node.left, assignments, visited)
                or unrestricted_filetypes(node.right, assignments, visited))
    return False


def check_source(z, theme):
    errors, warnings = [], []
    options = json.loads(Path(__file__).with_name("theme_options.json").read_text(encoding="utf-8"))
    if 'THIRD_PARTY_NOTICES.md' not in z.namelist():
        errors.append('Missing THIRD_PARTY_NOTICES.md (rule 7)')
    for name in z.namelist():
        path = Path(name)
        parts = {part.lower() for part in path.parts}
        if parts & {'venv', 'venvs', '.venv', '.djinn-runtime', 'runtime',
                    'site-packages', 'packages', 'models', '__pycache__'}:
            errors.append(f'{name}: bundled dependency/model/cache folder (rule 7)')
        if path.suffix.lower() in {
            '.whl', '.exe', '.dll', '.so', '.dylib', '.pyd', '.deb', '.rpm',
            '.onnx', '.pt', '.pth', '.pb', '.safetensors', '.gguf', '.tflite',
            '.ckpt', '.pyc', '.pyo', '.msi',
        }:
            errors.append(f'{name}: bundled binary, model or compiled file (rule 7)')
        if not name.endswith('.py'):
            continue
        try:
            tree = ast.parse(z.read(name))
        except SyntaxError as exc:
            errors.append(f'{name}: {exc}')
            continue
        aliases = {'theme'}
        direct = {}
        assignments = {}
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign):
                for target in n.targets:
                    if isinstance(target, ast.Name):
                        assignments.setdefault(target.id, []).append(n.value)
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
                assignments.setdefault(n.target.id, []).append(n.value)
            if isinstance(n, ast.Import):
                aliases.update(a.asname or a.name for a in n.names if a.name == 'theme')
            if isinstance(n, ast.ImportFrom) and n.module == 'theme':
                direct.update({a.asname or a.name: a.name for a in n.names})
                for alias in n.names:
                    if alias.name.startswith("_") or not hasattr(theme, alias.name):
                        errors.append(f"{name}:{n.lineno}: private or unknown theme import {alias.name} (rule 9)")
        for n in ast.walk(tree):
            loc = f'{name}:{getattr(n, "lineno", 0)}'
            if isinstance(n, ast.Attribute):
                if isinstance(n.value, ast.Name) and n.value.id in aliases:
                    if n.attr.startswith("_") or not hasattr(theme, n.attr):
                        errors.append(f"{loc}: private or unknown theme member {n.attr} (rule 9)")
                elif private_widget_field(n.attr):
                    # A legacy write-only flag does not access missing state,
                    # but is not portable and must not be used for new apps.
                    message = f"{loc}: private theme widget field {n.attr} (rule 9); use public config/cget and app-owned state"
                    (errors if isinstance(n.ctx, (ast.Load, ast.Del)) else warnings).append(message)
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            attr = f.attr if isinstance(f, ast.Attribute) else None
            if (isinstance(f, ast.Name) and f.id in ("getattr", "setattr", "delattr", "hasattr")
                    and len(n.args) >= 2 and isinstance(n.args[1], ast.Constant)
                    and isinstance(n.args[1].value, str)):
                field = n.args[1].value
                receiver = n.args[0]
                if isinstance(receiver, ast.Name) and receiver.id in aliases:
                    if field.startswith("_") or not hasattr(theme, field):
                        errors.append(f"{loc}: private or unknown theme member {field} (rule 9)")
                elif private_widget_field(field):
                    msg = f"{loc}: private theme widget field {field} (rule 9)"
                    (warnings if f.id == "setattr" else errors).append(msg)
            if attr in ('bind_all', 'unbind_all', 'mainloop'):
                errors.append(f'{loc}: prohibited {attr} (rule 9)')
            # A filetypes argument can belong to a direct dialog call, an alias,
            # or a wrapper. Inspect it regardless of the call target.
            for keyword in n.keywords:
                if keyword.arg == "filetypes" and unrestricted_filetypes(keyword.value, assignments):
                    errors.append(f"{loc}: All Files / wildcard picker is prohibited (rules 1, 17)")
            member = (f.attr if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in aliases else direct.get(f.id) if isinstance(f, ast.Name) else None)
            if not member:
                continue
            fn = getattr(theme, member, None)
            if fn is None or not callable(fn):
                errors.append(f'{loc}: unknown theme callable {member}')
                continue
            try:
                sig = inspect.signature(fn)
                if not any(isinstance(a, ast.Starred) for a in n.args) and all(k.arg for k in n.keywords):
                    sig.bind(*([None]*len(n.args)), **{k.arg: None for k in n.keywords})
            except TypeError as exc:
                errors.append(f'{loc}: theme.{member}: {exc}')
            except ValueError:
                pass
            if member in options and member != 'CardButton':
                for k in n.keywords:
                    if k.arg and k.arg not in options[member]:
                        errors.append(f'{loc}: theme.{member}: unsupported option {k.arg}')
            if member == 'CardButton' and n.keywords:
                extra = [k.arg for k in n.keywords if k.arg not in ('parent','text','command','icon','size')]
                if extra:
                    warnings.append(f'{loc}: CardButton ignores extra options: {extra}')
            if member == 'Button':
                for k in n.keywords:
                    if k.arg == 'kind' and isinstance(k.value, ast.Constant) and k.value.value not in ('default','primary','info','danger'):
                        warnings.append(f'{loc}: unknown Button kind; default palette used')
    return errors, warnings


def check_python(info):
    from packaging.specifiers import SpecifierSet, InvalidSpecifier
    errors = []
    def spec(value, field):
        if not isinstance(value, str) or not value.strip():
            errors.append(f'{field}: expected a nonempty PEP 440 version range')
            return None
        try:
            return SpecifierSet(value)
        except InvalidSpecifier:
            errors.append(f'{field}: invalid PEP 440 version range')
            return None
    gui = spec(info.get('requires_python', '>=3.12,<3.13'), 'requires_python')
    if gui is not None and not gui.contains('3.12.0'):
        errors.append('requires_python must support Djinn Bin’s Python 3.12')
    if 'external_python' in info:
        ext = info['external_python']
        if not isinstance(ext, dict):
            errors.append('external_python must be an object')
        else:
            spec(ext.get('version'), 'external_python.version')
            if type(ext.get('pip')) is not bool:
                errors.append('external_python.pip must be a boolean')
        if not any(n.get('name', '').strip().lower() == 'python' for n in info.get('system_needs', [])):
            errors.append('external_python requires a system_needs entry named Python')
    return errors



def check_setup_commands(info):
    """Check common Python setup commands without executing them (rule 14).

    This is not a shell interpreter. Complex/indirect commands still need review.
    """
    errors, warnings = [], []
    ident = re.sub(r"[^a-z0-9]+", "_", info["name"].lower()).strip("_")
    package_path = "{djinn_bin}/apps/" + ident + "/packages"
    # pip belongs to the venv itself; packages from requirements do not.
    builtins = set(sys.stdlib_module_names) | {"pip", "__future__"}
    for platform in ("linux", "windows"):
        field = "commands_" + platform
        prior_venv_install = set()
        for need in info.get("system_needs", []):
            for command in need.get(field, []):
                loc = f"{need['name']} / {field}"
                try:
                    tokens = shlex.split(command)
                except ValueError:
                    warnings.append(f"{loc}: check quoting manually (rule 14)")
                    continue
                for index, token in enumerate(tokens):
                    if token != "{python}":
                        if re.fullmatch(r"python(?:3(?:\.\d+)?)?(?:\.exe)?", token, re.I):
                            msg = f"{loc}: use {{python}} or verify the explicitly selected external interpreter (rule 14)"
                            (warnings if info.get("external_python") else errors).append(msg)
                        continue
                    tail = tokens[index + 1:]
                    options = []
                    while tail and tail[0].startswith("-") and tail[0] not in ("-m", "-c"):
                        options.append(tail.pop(0))
                    if len(tail) < 2 or tail[0] not in ("-m", "-c"):
                        warnings.append(f"{loc}: verify Python script imports in the selected interpreter (rule 14)")
                        continue
                    if tail[0] == "-m":
                        modules = {tail[1].split(".")[0]}
                    else:
                        try:
                            tree = ast.parse(tail[1])
                        except SyntaxError:
                            warnings.append(f"{loc}: check inline Python quoting and imports (rule 14)")
                            continue
                        modules = set()
                        for node in ast.walk(tree):
                            if isinstance(node, ast.Import):
                                modules.update(a.name.split(".")[0] for a in node.names)
                            elif isinstance(node, ast.ImportFrom) and node.module:
                                modules.add(node.module.split(".")[0])
                            elif isinstance(node, ast.Call) and (
                                isinstance(node.func, ast.Name) and node.func.id in ("__import__", "exec", "eval")
                                or isinstance(node.func, ast.Attribute) and node.func.attr in ("import_module", "run_module", "run_path")
                            ):
                                warnings.append(f"{loc}: dynamic Python imports need manual path verification (rule 14)")
                    if tail[:3] == ["-m", "pip", "install"]:
                        for arg in tail[3:]:
                            match = re.fullmatch(r"([A-Za-z0-9_-]+)(?:\[[^]]+\])?(?:[<>=!~].*)?", arg)
                            if match:
                                prior_venv_install.add(match.group(1).lower().replace("-", "_"))
                    external = modules - builtins
                    if not external:
                        continue
                    # Limit the automatic pass to the documented, quoted command forms.
                    prefix = command.split("{python}", 1)[0].rstrip()
                    expected = (f'PYTHONPATH="{package_path}"' if platform == "linux"
                                else f'set "PYTHONPATH={package_path}" &&')
                    if "sudo" in tokens[:index]:
                        errors.append(f"{loc}: never run Python with user-writable packages under sudo (rule 14)")
                    if any(re.fullmatch(r"-[A-Za-z]*[IE][A-Za-z]*", opt) for opt in options):
                        errors.append(f"{loc}: -I/-E ignores PYTHONPATH (rule 14)")
                    if not prefix.endswith(expected):
                        msg = (f"{loc}: {', '.join(sorted(external))} not guaranteed in the venv. "
                               f"Use {expected} {{python}} ... for app requirements (rule 14)")
                        if {m.lower().replace("-", "_") for m in external} <= prior_venv_install:
                            warnings.append(msg + "; verify the earlier venv install supplies these imports")
                        else:
                            errors.append(msg)
    return errors, warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--startup', action='store_true', help='Execute trusted app in temporary Djinn Bin tree; NOT a sandbox')
    args = parser.parse_args()
    # Reference/aio_paths.py expects the real Files/AIO/System hierarchy.
    # A template extracted to C:\DjinnTemplate (or /DjinnTemplate) is too shallow.
    # Always give the reference modules a disposable, correctly nested hub.
    try:
        with tempfile.TemporaryDirectory(prefix="djinn-check-") as tmp:
            system = Path(tmp) / "DjinnBin" / "Files" / "AIO" / "System"
            shutil.copytree(Path(__file__).resolve().parent / "Reference", system)
            sys.path.insert(0, str(system))
            try:
                import aio_djinn
                import theme
            except ImportError as exc:
                print(f"NOT TESTED: missing checker dependency: {exc}")
                return 2
            info = aio_djinn.inspect(args.archive)
            with zipfile.ZipFile(args.archive) as z:
                errors, warnings = check_source(z, theme)
                warnings.extend(category_warnings(info))
                errors.extend(check_python(info))
                setup_errors, setup_warnings = check_setup_commands(info)
                errors.extend(setup_errors)
                warnings.extend(setup_warnings)
    except Exception as exc:
        print(f"FAIL: {exc}")
        return 1
    print(f'ADD CHECK PASS: {info["name"]} {info["version"]}', flush=True)
    for msg in errors:
        print('FAIL:', msg)
    for msg in warnings:
        print('REVIEW:', msg)
    if errors:
        return 1
    if args.startup:
        try:
            return subprocess.run([sys.executable, str(Path(__file__).with_name('startup_test.py')), str(args.archive.resolve())], timeout=30).returncode
        except subprocess.TimeoutExpired:
            print('FAIL: startup test timed out')
            return 1
    print('STARTUP NOT TESTED. Behavioral rules need separate testing.')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
