"""Reusable verified Pi runtime setup extracted from the grid application."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from typing import Mapping

from dotenv import dotenv_values
from capability_agent.runtime.catalog import ProviderCatalog
from capability_agent.runtime.environment import RuntimeHost
from capability_agent.runtime.extension import ExtensionSpec, PiExtensionLocator
from capability_agent.runtime.locator import PiRuntimeLocator
from capability_agent.runtime.lock import PiRuntimeLock
from capability_agent.runtime.models import CliLLMOptions, ConfigurationError, ResolvedLLM
from capability_agent.runtime.resolver import resolve_llm

from .harness import HarnessRuntimeConfigurationError


_LLM_ENV_ALIASES = {
    "GRID_AGENT_LLM_PROVIDER": "CAPABILITY_AGENT_LLM_PROVIDER",
    "GRID_AGENT_LLM_MODEL": "CAPABILITY_AGENT_LLM_MODEL",
    "GRID_AGENT_LLM_BASE_URL": "CAPABILITY_AGENT_LLM_BASE_URL",
    "GRID_AGENT_LLM_API_KEY_ENV": "CAPABILITY_AGENT_LLM_API_KEY_ENV",
    "GRID_AGENT_LLM_TIMEOUT_SECONDS": "CAPABILITY_AGENT_LLM_TIMEOUT_SECONDS",
    "GRID_AGENT_LLM_MAX_RETRIES": "CAPABILITY_AGENT_LLM_MAX_RETRIES",
}


def load_runtime_environment(
    repo_root: Path, environment: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Load the project .env layer and expose legacy LLM settings to Kernel."""

    root = Path(repo_root).resolve()
    dotenv_layer = {
        key: value
        for key, value in dotenv_values(root / ".env").items()
        if value is not None
    }
    merged = {**dotenv_layer, **dict(os.environ if environment is None else environment)}
    for source, target in _LLM_ENV_ALIASES.items():
        value = merged.get(source)
        if value is not None:
            merged[target] = value
    return merged


def resolve_harness_llm(repo_root: Path, environment: dict[str, str], *,
                        workbench_selection: Mapping[str, str] | None = None) -> ResolvedLLM:
    """Resolve application-selected Harness Provider settings at one shared seam."""

    compatible_workbench = (environment.get("CAPSTONE_RUNTIME_PROFILE") == "capstone-workbench-v1"
        and (workbench_selection is not None or (
            environment.get("CAPSTONE_PUBLIC_PROVIDER") == "openai-compatible"
            and not environment.get("CAPABILITY_AGENT_LLM_PROVIDER"))))
    workbench_base_url: str | None = None
    if compatible_workbench:
        from .workbench_llm_profiles import ProfileRegistry
        registry = ProfileRegistry(repo_root / "configs/runtime/workbench-llm-profiles.json", environment=environment)
        profile = registry.resolve(workbench_selection if workbench_selection is not None else registry.freeze())
        workbench_base_url = profile['base_url']
        environment = dict(environment)
        environment.update(CAPABILITY_AGENT_LLM_PROVIDER=("openai" if profile["provider"] == "openai-compatible" else profile["provider"]),
            CAPABILITY_AGENT_LLM_MODEL=profile["model"],
            CAPABILITY_AGENT_LLM_BASE_URL=("https://api.openai.com/v1" if profile["provider"] == "openai-compatible" else profile["base_url"]),
            CAPABILITY_AGENT_LLM_API_KEY_ENV="CAPSTONE_WORKBENCH_RESOLVED_KEY",
            CAPSTONE_WORKBENCH_RESOLVED_KEY=profile["key"])
    environment.setdefault(
        "CAPABILITY_AGENT_LLM_PROVIDER",
        environment.get("CAPSTONE_PUBLIC_PROVIDER", "deepseek"),
    )
    environment.setdefault(
        "CAPABILITY_AGENT_LLM_MODEL",
        environment.get("CAPSTONE_PUBLIC_MODEL", "deepseek-flash"),
    )
    try:
        resolved = resolve_llm(
            catalog=ProviderCatalog.load(repo_root / "configs/llm-providers.json"),
            cli=CliLLMOptions(),
            environ=environment,
            env_file=repo_root / ".env",
        )
        if workbench_base_url is not None:
            # The registered workbench profile owns private HTTP targets.
            resolved = replace(resolved, config=replace(resolved.config, base_url=workbench_base_url))
        if ((environment.get("CAPSTONE_RUNTIME_PROFILE") == "capstone-dev-trial-v1" or compatible_workbench)
                and resolved.config.provider == "openai"
                and resolved.config.base_url.rstrip("/") != "https://api.openai.com/v1"):
            resolved = replace(resolved, config=replace(
                resolved.config, compatibility_profile="openai-completions"))
        return resolved
    except ConfigurationError:
        raise HarnessRuntimeConfigurationError("Thread runtime configuration is invalid") from None


def resolve_recognition_llm(repo_root: Path, environment: dict[str, str], execution: ResolvedLLM) -> ResolvedLLM:
    """Select a separately configured recognition role without changing execution."""
    names = {"PROVIDER": "PROVIDER", "MODEL": "MODEL", "API_KEY_ENV": "API_KEY_ENV", "BASE_URL": "BASE_URL"}
    if not any(environment.get("CAPSTONE_RECOGNITION_" + key) for key in names):
        return execution
    selected = dict(environment)
    if selected.get("CAPSTONE_RECOGNITION_PROVIDER"):
        for key in names:
            selected.pop("CAPABILITY_AGENT_LLM_" + key, None)
    for key, target in names.items():
        if selected.get("CAPSTONE_RECOGNITION_" + key):
            selected["CAPABILITY_AGENT_LLM_" + target] = selected["CAPSTONE_RECOGNITION_" + key]
    try:
        return resolve_llm(catalog=ProviderCatalog.load(repo_root / "configs/llm-providers.json"),
                           cli=CliLLMOptions(), environ=selected, dotenv_values={})
    except ConfigurationError:
        raise HarnessRuntimeConfigurationError("Thread recognition configuration is invalid") from None


def build_runtime_host(
    repo_root: Path, profile: object, environment: Mapping[str, str] | None = None,
    *, system_policy_path: Path | None = None,
) -> RuntimeHost:
    """Resolve the existing pinned Pi assets for any registered application."""

    root = Path(repo_root).resolve()
    domains = getattr(profile, "domains", ())
    if not domains:
        raise ValueError("application profile has no domain binding")
    runtime_environment = load_runtime_environment(root, environment)
    runtime_lock = PiRuntimeLock.load(root / "configs/runtime/pi-runtime.lock.json")
    command = PiRuntimeLocator(
        root / ".grid-agent/runtime/pi", runtime_environment,
        runtime_lock=runtime_lock, command_env_name="GRID_AGENT_PI_COMMAND",
    ).resolve()
    extension = PiExtensionLocator(
        root,
        spec=ExtensionSpec(
            package_name="@capability-agent/pi-tools",
            package_version="0.1.0",
            candidates=(Path("packages/pi-capability-tools"),),
        ),
    ).resolve()
    manifest = domains[0].profile.manifest
    if system_policy_path is None:
        system_policy_path = getattr(manifest, "system_policy_path", None)
    if not isinstance(system_policy_path, Path):
        raise ValueError("application system policy is unavailable")
    model_library_dir = runtime_environment.get("CAPSTONE_PYPSA_MODEL_LIBRARY_DIR")
    if not model_library_dir:
        model_library_dir = str(root / ".grid-agent/runtime/pypsa-models")
    extra_environment = {"CAPSTONE_PYPSA_MODEL_LIBRARY_DIR": model_library_dir}
    grid_model_library_dir = runtime_environment.get("CAPSTONE_GRID_MODEL_LIBRARY_DIR")
    if not grid_model_library_dir:
        default_grid_dir = root / ".grid-agent/runtime/sgai-models"
        if (default_grid_dir / "manifest.json").is_file():
            grid_model_library_dir = str(default_grid_dir)
    if grid_model_library_dir:
        extra_environment["CAPSTONE_GRID_MODEL_LIBRARY_DIR"] = grid_model_library_dir
    return RuntimeHost(
        command=command,
        project_pi_dir=root / ".grid-agent/auth/pi",
        extension_path=extension,
        system_policy_path=system_policy_path,
        extra_environment=extra_environment,
    )
