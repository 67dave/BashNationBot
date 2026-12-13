"""Shared BashNation AI model configuration."""

VERSION = "1.0"

DEFAULT_MODEL = "gpt-6.1-terra"

MODEL_PROFILES = {
    "gpt-5-mini": {
        "input_rate": 0.25,
        "output_rate": 2.00,
        "reasoning_effort": "minimal",
        "generation_enabled": False,
    },
    "gpt-5-mini-2025-08-07": {
        "input_rate": 0.25,
        "output_rate": 2.00,
        "reasoning_effort": "minimal",
        "generation_enabled": False,
    },
    "gpt-6.1-terra": {
        "input_rate": 1.00,
        "output_rate": 5.00,
        "reasoning_effort": "low",
        "generation_enabled": True,
    },
}

def profile(model):
    if model not in MODEL_PROFILES:
        raise ValueError("Unconfigured AI model.")
    return dict(MODEL_PROFILES[model])

def supported(model):
    return MODEL_PROFILES.get(
        model, {}
    ).get("generation_enabled", False)

def reasoning(model):
    if not supported(model):
        raise ValueError("AI model unavailable.")
    return {
        "effort": profile(model)["reasoning_effort"]
    }

def estimated_cost(model, input_tokens, output_tokens):
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("Invalid token counts.")

    p = profile(model)

    return (
        input_tokens * p["input_rate"]
        + output_tokens * p["output_rate"]
    ) / 1000000

def reservation(model):
    if not supported(model):
        raise ValueError("AI model unavailable.")

    # Conservative initial allowance for bounded
    # generation requests. Not a provider billing cap.
    return 0.05
