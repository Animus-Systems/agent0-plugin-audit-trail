from __future__ import annotations

from dataclasses import dataclass, field
import importlib.util
from pathlib import Path
import sys
import types

import pytest


ROOT = Path(__file__).resolve().parents[1]


def _install_helpers_stubs() -> None:
    helpers_pkg = types.ModuleType("helpers")
    helpers_pkg.__path__ = []  # type: ignore[attr-defined]
    sys.modules.setdefault("helpers", helpers_pkg)

    extension_mod = types.ModuleType("helpers.extension")

    class Extension:
        def __init__(self, agent=None, **kwargs):
            self.agent = agent
            self.kwargs = kwargs

    extension_mod.Extension = Extension
    sys.modules["helpers.extension"] = extension_mod

    plugins_mod = types.ModuleType("helpers.plugins")

    def get_plugin_config(plugin_name: str, agent=None):
        return getattr(agent, "_plugin_config", {}) if agent is not None else {}

    plugins_mod.get_plugin_config = get_plugin_config
    sys.modules["helpers.plugins"] = plugins_mod

    projects_mod = types.ModuleType("helpers.projects")

    def get_context_project_name(context):
        return getattr(context, "project_name", None)

    def get_project_folder(project_name: str):
        return str(ROOT / ".tmp-projects" / project_name)

    projects_mod.get_context_project_name = get_context_project_name
    projects_mod.get_project_folder = get_project_folder
    sys.modules["helpers.projects"] = projects_mod

    tokens_mod = types.ModuleType("helpers.tokens")
    tokens_mod.approximate_tokens = lambda text: max(1, len(str(text)) // 4) if text else 0
    sys.modules["helpers.tokens"] = tokens_mod

    api_mod = types.ModuleType("helpers.api")

    class ApiHandler:
        def __init__(self, app=None, thread_lock=None):
            self.app = app
            self.thread_lock = thread_lock

        def use_context(self, ctxid: str, create_if_not_exists: bool = True):
            return None

    api_mod.ApiHandler = ApiHandler
    api_mod.Request = object
    api_mod.Response = object
    sys.modules["helpers.api"] = api_mod


def _install_agent_stub() -> None:
    agent_mod = types.ModuleType("agent")

    @dataclass
    class LoopData:
        user_message: object | None = None
        last_response: str = ""
        params_persistent: dict = field(default_factory=dict)
        params_temporary: dict = field(default_factory=dict)

    class Agent:
        DATA_NAME_SUPERIOR = "_superior"
        DATA_NAME_SUBORDINATE = "_subordinate"

    agent_mod.LoopData = LoopData
    agent_mod.Agent = Agent
    sys.modules["agent"] = agent_mod


def _install_package_alias() -> None:
    usr_pkg = sys.modules.setdefault("usr", types.ModuleType("usr"))
    usr_pkg.__path__ = []  # type: ignore[attr-defined]

    plugins_pkg = sys.modules.setdefault("usr.plugins", types.ModuleType("usr.plugins"))
    plugins_pkg.__path__ = []  # type: ignore[attr-defined]

    spec = importlib.util.spec_from_file_location(
        "usr.plugins.ciq_audit_trail",
        ROOT / "__init__.py",
        submodule_search_locations=[str(ROOT)],
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Failed to install plugin package alias")
    module = importlib.util.module_from_spec(spec)
    sys.modules["usr.plugins.ciq_audit_trail"] = module
    spec.loader.exec_module(module)


@pytest.fixture(autouse=True, scope="session")
def bootstrap_imports():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    _install_helpers_stubs()
    _install_agent_stub()
    _install_package_alias()
    (ROOT / ".tmp-projects").mkdir(exist_ok=True)
