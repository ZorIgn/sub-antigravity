from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import SubAntigravityError


@dataclass(frozen=True, slots=True)
class ModelInfo:
    slug: str
    label: str

    def to_dict(self) -> dict[str, str]:
        return {"slug": self.slug, "label": self.label}


def parse_models(output: str) -> list[ModelInfo]:
    models: list[ModelInfo] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.lower().startswith("fetching available models"):
            continue
        if "\t" in line:
            slug, label = line.split("\t", 1)
        else:
            parts = line.split(maxsplit=1)
            if len(parts) != 2 or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", parts[0]):
                continue
            slug, label = parts
        slug = slug.strip()
        if re.fullmatch(r"[a-z0-9][a-z0-9._-]*", slug):
            models.append(ModelInfo(slug=slug, label=label.strip()))
    return models


def choose_default_model(models: list[ModelInfo]) -> ModelInfo:
    """Choose the newest highest-effort Gemini Flash, with a Gemini-only fallback."""

    gemini = [model for model in models if model.slug.startswith("gemini-")]
    if not gemini:
        raise SubAntigravityError(
            "NO_GEMINI_MODELS",
            "Antigravity returned no Gemini models for this account.",
        )

    flash = [model for model in gemini if "flash" in model.slug]
    if flash:
        return max(flash, key=_gemini_score)

    pro = [model for model in gemini if "pro" in model.slug]
    if pro:
        return max(pro, key=_gemini_score)

    return max(gemini, key=_gemini_score)


def _gemini_score(model: ModelInfo) -> tuple[tuple[int, ...], int, str]:
    text = f"{model.slug} {model.label}".lower()
    if "thinking" in text or "high" in text:
        reasoning = 30
    elif "medium" in text:
        reasoning = 20
    elif "low" in text:
        reasoning = 10
    else:
        reasoning = 0

    version = tuple(int(part) for part in re.findall(r"\d+", model.slug)[:4])
    version = version + (0,) * (4 - len(version))
    return version, reasoning, model.slug
