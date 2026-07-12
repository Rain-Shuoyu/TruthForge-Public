"""Configuration profiles for reproducible system comparisons."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ProfileName = Literal["full", "no_reflection", "no_memory", "single_agent"]


@dataclass(frozen=True)
class RunProfile:
    name: ProfileName
    enable_reflection: bool
    enable_case_memory: bool
    memory_commit_enabled: bool
    run_mode: Literal["multi_agent", "single_agent"]


PROFILES: dict[ProfileName, RunProfile] = {
    "full": RunProfile("full", True, True, True, "multi_agent"),
    "no_reflection": RunProfile("no_reflection", False, True, True, "multi_agent"),
    "no_memory": RunProfile("no_memory", True, False, False, "multi_agent"),
    "single_agent": RunProfile("single_agent", False, False, False, "single_agent"),
}


def get_profile(name: str, *, evaluation_mode: bool) -> RunProfile:
    try:
        profile = PROFILES[name]  # type: ignore[index]
    except KeyError as error:
        raise ValueError(f"Unknown run profile: {name}") from error
    if evaluation_mode:
        return RunProfile(
            name=profile.name,
            enable_reflection=profile.enable_reflection,
            enable_case_memory=profile.enable_case_memory,
            memory_commit_enabled=False,
            run_mode=profile.run_mode,
        )
    return profile
