#!/usr/bin/env python3
"""Build GitHub Pages HTML for a Colosseum first-party plugin.
"""

from __future__ import annotations

import argparse
import ast
import shutil
import subprocess
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

# --- per-plugin constants (edit when copying) ---
TITLE = "Colosseum Equipment"
SLUG = "equipment"
# (rst_stem, import_module, displayed col.* path)
API_MODULES: tuple[tuple[str, str, str], ...] = (
    ("asg", "colosseum_equipment.api.asg", "col.equipment.asg"),
    ("attn", "colosseum_equipment.api.attn", "col.equipment.attn"),
    ("dmm", "colosseum_equipment.api.dmm", "col.equipment.dmm"),
    ("eload", "colosseum_equipment.api.eload", "col.equipment.eload"),
    ("freqcounter", "colosseum_equipment.api.freqcounter", "col.equipment.freqcounter"),
    ("gnss", "colosseum_equipment.api.gnss", "col.equipment.gnss"),
    ("jtag", "colosseum_equipment.api.jtag", "col.equipment.jtag"),
    ("oscope", "colosseum_equipment.api.oscope", "col.equipment.oscope"),
    ("phasenoiseanalyzer", "colosseum_equipment.api.phasenoiseanalyzer", "col.equipment.phasenoiseanalyzer"),
    ("psu", "colosseum_equipment.api.psu", "col.equipment.psu"),
    ("pwrmeter", "colosseum_equipment.api.pwrmeter", "col.equipment.pwrmeter"),
    ("relay", "colosseum_equipment.api.relay", "col.equipment.relay"),
    ("rfswitch", "colosseum_equipment.api.rfswitch", "col.equipment.rfswitch"),
    ("rtsa", "colosseum_equipment.api.rtsa", "col.equipment.rtsa"),
    ("scpi", "colosseum_equipment.api.scpi", "col.equipment.scpi"),
    ("serial", "colosseum_equipment.api.serial", "col.equipment.serial"),
    ("tools", "colosseum_equipment.api.tools", "col.equipment.tools"),
    ("speca", "colosseum_equipment.api.speca", "col.equipment.speca"),
    ("vna", "colosseum_equipment.api.vna", "col.equipment.vna"),
    ("vsg", "colosseum_equipment.api.vsg", "col.equipment.vsg"),
    ("analyzer", "colosseum_equipment.io.api.analyzer", "col.io.analyzer"),
    ("dio", "colosseum_equipment.io.api.dio", "col.io.dio"),
    ("i2c", "colosseum_equipment.io.api.i2c", "col.io.i2c"),
    ("onewire", "colosseum_equipment.io.api.onewire", "col.io.onewire"),
    ("spi", "colosseum_equipment.io.api.spi", "col.io.spi"),
)
# Optional single-function pages: (rst_stem, "module:qualname", displayed name)
API_FUNCTIONS: tuple[tuple[str, str, str], ...] = (
    ("autoconfig", "colosseum_equipment.api._autoconfig.autoconfig", "col.equipment.autoconfig"),
    (
        "load_calibration",
        "colosseum_equipment.api.calibration.load_calibration",
        "col.equipment.load_calibration",
    ),
)
GUIDES: tuple[str, ...] = (
    "docs/sphinx/source/guides/documentation-history.rst",
    "docs/sphinx/source/guides/jtag.rst",
    "docs/sphinx/source/guides/digilent-ad3.rst",
    "docs/sphinx/source/guides/api_conventions.rst",
    "docs/sphinx/source/guides/getting_started.rst",
    "docs/sphinx/source/guides/transports_support.rst",
    "docs/sphinx/source/guides/rf_equipment.rst",
    "docs/sphinx/source/guides/io_digital.rst",
    "docs/sphinx/source/guides/serial_ports.rst",
    "docs/sphinx/source/guides/instrument_workflows.rst",
    "docs/equipment/masks.md",
    "docs/equipment/driver-documentation-requests.md",
)
CONFIG_REFERENCE: tuple[str, ...] = (
    "docs/sphinx/source/config_reference.rst",
    "docs/sphinx/source/config_instruments.rst",
    "docs/sphinx/source/config_io.rst",
)
CONFIG_PACKAGE = "colosseum_equipment"
# --- end per-plugin constants ---

HUB_URL = "https://tps01.github.io/colosseum-core/"
REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD_ROOT = REPO_ROOT / "build" / "pages"
SITE_SOURCE = BUILD_ROOT / "source"
HTML_DIR = BUILD_ROOT / "html"

_GUIDE_XREF_REPLACEMENTS = (
    (":doc:`configuration`", "the Colosseum **configuration** guide (core hub)"),
    (":doc:`platform_notes`", "Colosseum **platform notes** (core hub)"),
    ("**Bench configuration reference**", "**config TOML** sections documented by this plugin"),
)

_MOCK_IMPORTS = (
    "clr",
    "System",
    "FlaUI",
    "mss",
    "Xlib",
    "pywinauto",
    "comtypes",
)


def _read_version() -> str:
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def _pandoc_readme(dest: Path) -> None:
    readme = REPO_ROOT / "README.md"
    if not readme.is_file():
        raise SystemExit(f"Missing README: {readme}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["pandoc", str(readme), "-f", "markdown", "-t", "rst", "-o", str(dest)],
        check=True,
    )


def _sanitize_guide(text: str) -> str:
    for old, new in _GUIDE_XREF_REPLACEMENTS:
        text = text.replace(old, new)
    return text


def _write_conf(version: str) -> None:
    pages_url = f"https://tps01.github.io/colosseum-{SLUG}/"
    mocks = ", ".join(f'"{name}"' for name in _MOCK_IMPORTS)
    conf = f'''"""Sphinx configuration for {TITLE} GitHub Pages."""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

project = "{TITLE}"
copyright = "tps01"
author = "tps01"
release = "{version}"

master_doc = "index"
root_doc = "index"

extensions = ["sphinx.ext.autodoc"]

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

html_theme = "alabaster"
html_static_path = ["_static"]
html_logo = "_static/colosseum-logo.png"
html_favicon = "_static/colosseum.ico"
html_theme_options = {{
    "logo_name": True,
}}
html_baseurl = "{pages_url}"

autodoc_member_order = "bysource"
autodoc_typehints = "signature"
autodoc_default_options = {{
    "members": True,
    "undoc-members": False,
    "show-inheritance": False,
}}
autodoc_mock_imports = [{mocks}]


def _document_controls(app, what, name, obj, options, lines):
    kind = getattr(obj, "__colosseum_decorator__", None)
    if not kind:
        return
    documented = "\\n".join(lines)
    controls = {{
        "optional": "False by default. True excludes unsuccessful outcomes from the aggregate result; commands and measurements also suppress operation exceptions. A failed optional measurement returns None.",
        "description": "Verification label in summaries and reports; omitted or blank uses the evidence key.",
        "requirements": "Requirement identifiers attached to this verification. A comma-separated string or a list; omitted attaches none.",
    }}
    for parameter, description in controls.items():
        if parameter in inspect.signature(obj).parameters and f":param {{parameter}}:" not in documented:
            lines.extend(["", f":param {{parameter}}: {{description}}"])
    documented = "\\n".join(lines)
    missing = [parameter for parameter in inspect.signature(obj).parameters
               if parameter not in ("args", "kwargs")
               and f":param {{parameter}}:" not in documented]
    if missing:
        raise ValueError(f"{{name}} has undocumented parameters: {{', '.join(missing)}}")


def setup(app):
    app.connect("autodoc-process-docstring", _document_controls)
'''
    (SITE_SOURCE / "conf.py").write_text(conf, encoding="utf-8")


def _write_module_page(stem: str, module: str, col_path: str) -> str:
    api_dir = SITE_SOURCE / "api"
    api_dir.mkdir(parents=True, exist_ok=True)
    title = col_path
    body = f"""{title}
{"=" * len(title)}

User-facing APIs under ``{col_path}`` (``import colosseum as col``).

.. automodule:: {module}
   :members:
   :exclude-members: get_logger

See :doc:`/guides/api_conventions` for evidence, optional failures, and defaults.
"""
    (api_dir / f"{stem}.rst").write_text(body, encoding="utf-8")
    return f"api/{stem}"


def _write_function_page(stem: str, target: str, col_path: str) -> str:
    api_dir = SITE_SOURCE / "api"
    api_dir.mkdir(parents=True, exist_ok=True)
    title = col_path
    body = f"""{title}
{"=" * len(title)}

.. autofunction:: {target}

See :doc:`/guides/api_conventions` for evidence and failure behavior.
"""
    (api_dir / f"{stem}.rst").write_text(body, encoding="utf-8")
    return f"api/{stem}"


def _write_index(
    api_docs: list[str],
    config_names: list[str],
) -> None:
    lines = [
        TITLE,
        "=" * len(TITLE),
        "",
        "Control bench instruments and serial/SCPI connections with ``col.equipment.*``, and bus adapters with ``col.io.*``.",
        "",
        f"`Colosseum core documentation hub <{HUB_URL}>`__",
        "",
    ]
    sections = (
        ("Overview", ["readme"]),
        ("Getting started", ["guides/getting_started"]),
        ("API reference", api_docs + ["guides/api_conventions"]),
        ("Config reference", config_names),
        ("Workflows", ["guides/instrument_workflows", "guides/rf_equipment", "guides/masks"]),
        ("Development", ["guides/driver-documentation-requests"]),
    )
    for caption, names in sections:
        if names:
            depth = 2 if caption == "API reference" else 1
            lines.extend([".. toctree::", f"   :maxdepth: {depth}", "   :titlesonly:", f"   :caption: {caption}", ""])
            lines.extend(f"   {name}" for name in names)
            lines.append("")
    (SITE_SOURCE / "index.rst").write_text("\n".join(lines), encoding="utf-8")
    _copy_branding()


def _copy_branding() -> None:
    """Copy Colosseum logo/favicon from a colosseum-core checkout when present."""
    static = SITE_SOURCE / "_static"
    static.mkdir(parents=True, exist_ok=True)
    candidates = (
        REPO_ROOT / ".deps" / "colosseum-core" / "docs" / "sphinx" / "source" / "_static",
        REPO_ROOT.parent / "colosseum-core" / "docs" / "sphinx" / "source" / "_static",
    )
    core_static = next((path for path in candidates if path.is_dir()), None)
    if core_static is None:
        return
    for name in ("colosseum-logo.png", "colosseum.ico"):
        src = core_static / name
        if src.is_file():
            shutil.copy2(src, static / name)


def _config_reference_text() -> str:
    chunks: list[str] = []
    for rel in CONFIG_REFERENCE:
        path = REPO_ROOT / rel
        if not path.is_file():
            raise SystemExit(f"Missing config reference: {path}")
        chunks.append(path.read_text(encoding="utf-8"))
    return "\n".join(chunks)


def _check_config_reference() -> None:
    """Fail when a registered id field or key is absent from the config RST."""
    import importlib
    import re

    from colosseum.plugins.registry import PluginRegistry

    package = importlib.import_module(CONFIG_PACKAGE)
    registry = PluginRegistry()
    package.register(registry)
    text = _config_reference_text()
    missing: list[str] = []
    for spec in registry.config_section_specs():
        names = (spec.id_field, *spec.required_keys, *spec.optional_keys)
        for key in names:
            if re.search(rf"(?<![\w]){re.escape(key)}(?![\w])", text) is None:
                missing.append(f"{spec.dotted_path}.{key}")
    if missing:
        raise SystemExit(
            "Config reference missing registered keys: " + ", ".join(missing),
        )


def _stage_config_reference() -> list[str]:
    names: list[str] = []
    for rel in CONFIG_REFERENCE:
        src = REPO_ROOT / rel
        name = src.stem
        names.append(name)
        (SITE_SOURCE / f"{name}.rst").write_text(
            src.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
    return names


def _stage_api_topics() -> None:
    """Add task-specific documentation to the generated API reference pages."""
    topics = REPO_ROOT / "docs" / "sphinx" / "source" / "api"
    for source in sorted(topics.glob("*.rst")):
        target = SITE_SOURCE / "api" / source.name
        topic = _sanitize_guide(source.read_text(encoding="utf-8")).strip()
        if target.is_file():
            page = target.read_text(encoding="utf-8").rstrip()
            target.write_text(f"{page}\n\n{topic}\n", encoding="utf-8")
        else:
            target.write_text(topic + "\n", encoding="utf-8")


def _add_api_navigation() -> list[str]:
    """Group the reference by public namespace while keeping the module URLs."""
    for group in ("equipment", "io"):
        target = SITE_SOURCE / "api" / f"{group}.rst"
        page = target.read_text(encoding="utf-8").rstrip()
        pages = sorted(stem for stem, _, col_path in (*API_MODULES, *API_FUNCTIONS)
                       if col_path.startswith(f"col.{group}."))
        toc = "\n".join(f"   {stem}" for stem in pages)
        title, rule, body = page.split("\n", 2)
        target.write_text(
            f"{title}\n{rule}\n\n.. toctree::\n   :maxdepth: 1\n\n{toc}\n\n{body.strip()}\n",
            encoding="utf-8",
        )
    return ["api/equipment", "api/io"]


def stage() -> None:
    # Check both namespaces before rendering their public API indexes.
    for namespace, rel_path in (
        ("col.equipment", "colosseum_equipment/api/__init__.py"),
        ("col.io", "colosseum_equipment/io/api/__init__.py"),
    ):
        source = (REPO_ROOT / rel_path).read_text(encoding="utf-8-sig")
        exported = next(
            ast.literal_eval(node.value)
            for node in ast.parse(source).body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "__all__" for target in node.targets)
        )
        documented = {
            col_path.rsplit(".", 1)[-1]
            for _, _, col_path in (*API_MODULES, *API_FUNCTIONS)
            if col_path.rsplit(".", 1)[0] == namespace
        }
        if missing := set(exported) - documented:
            raise SystemExit(f"Public API missing from {namespace} Pages inventory: {sorted(missing)}")
    _check_config_reference()
    if SITE_SOURCE.exists():
        shutil.rmtree(SITE_SOURCE)
    SITE_SOURCE.mkdir(parents=True)

    _pandoc_readme(SITE_SOURCE / "readme.rst")

    api_docs: list[str] = []
    for stem, module, col_path in API_MODULES:
        api_docs.append(_write_module_page(stem, module, col_path))
    for stem, target, col_path in API_FUNCTIONS:
        api_docs.append(_write_function_page(stem, target, col_path))
    if not api_docs:
        raise SystemExit("API_MODULES / API_FUNCTIONS must list at least one public API")

    guides_dir = SITE_SOURCE / "guides"
    for rel in GUIDES:
        src = REPO_ROOT / rel
        if not src.is_file():
            raise SystemExit(f"Missing guide: {src}")
        guides_dir.mkdir(parents=True, exist_ok=True)
        name = Path(rel).stem
        text = src.read_text(encoding="utf-8")
        if src.suffix == ".md":
            text = subprocess.check_output(
                ["pandoc", "-f", "markdown", "-t", "rst"],
                input=text,
                text=True,
                encoding="utf-8",
            )
        text = _sanitize_guide(text)
        (guides_dir / f"{name}.rst").write_text(text, encoding="utf-8")

    _stage_api_topics()
    _write_conf(_read_version())
    config_names = _stage_config_reference()
    _write_index(_add_api_navigation(), config_names)


def build_html() -> Path:
    stage()
    if HTML_DIR.exists():
        shutil.rmtree(HTML_DIR)
    HTML_DIR.mkdir(parents=True)
    # Report all warnings, then fail the build if any remain.
    subprocess.run(
        [
            sys.executable,
            "-m",
            "sphinx",
            "-b",
            "html",
            "-W",
            "--keep-going",
            str(SITE_SOURCE),
            str(HTML_DIR),
        ],
        check=True,
    )
    (HTML_DIR / "version.txt").write_text(_read_version() + "\n", encoding="utf-8")
    return HTML_DIR


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"Build {TITLE} GitHub Pages HTML")
    parser.add_argument(
        "--stage-only",
        action="store_true",
        help="Stage Sphinx sources without building HTML",
    )
    args = parser.parse_args(argv)
    if args.stage_only:
        stage()
        print(SITE_SOURCE)
        return 0
    out = build_html()
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
