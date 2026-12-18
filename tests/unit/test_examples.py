"""Every setting the code knows must be in its example file: `/update` finds what's new for
existing users by comparing their private files with these examples (AGENTS.md)."""

from pathlib import Path

import pytest
import yaml
from pydantic import BaseModel

from job_agent.apply.voluntary import Voluntary
from job_agent.config import Settings
from job_agent.facts import Facts

ROOT = Path(__file__).parents[2]


@pytest.mark.parametrize(
    ("model", "example"),
    [(Facts, "config/facts.example.yaml"), (Voluntary, "config/voluntary.example.yaml")],
)
def test_example_yaml_lists_every_field(model: type[BaseModel], example: str) -> None:
    keys = set((yaml.safe_load((ROOT / example).read_text()) or {}).keys())
    assert set(model.model_fields) - keys == set(), f"add the missing keys to {example}"
    assert keys - set(model.model_fields) == set(), f"{example} has keys the code doesn't know"


def test_env_example_lists_every_setting() -> None:
    lines = (ROOT / ".env.example").read_text().splitlines()
    keys = {ln.split("=", 1)[0].strip().lower() for ln in lines if "=" in ln and ln[:1] != "#"}
    assert set(Settings.model_fields) - keys == set(), "add the missing settings to .env.example"
