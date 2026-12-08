# apps/api/services/brand_kits/prompt_block.py

"""Render the run's Brand Kit, or the question to ask, as the `brand` prompt block."""

from services.brand_kits.domain import AgentBrandKit, BrandKitChoice, RunBrand

_CREATIVE_WORK = "charts, videos, images, documents, presentations, pages, and ad copy"


def render_brand_block(brand: RunBrand) -> str:
    """Empty when the workspace has no confirmed kits. Stable for a conversation's choice."""
    if not brand.choices:
        return ""
    if brand.kit is not None:
        return _render_kit(brand.kit)
    if brand.mode == "ask":
        return (
            "## Brand\n\n"
            "This workspace has several Brand Kits and this conversation hasn't chosen one: "
            f"{_list_choices(brand.choices)}.\n"
            f"Before your first creative step ({_CREATIVE_WORK}), ask the person which brand "
            "to use, and don't guess. Then call use_brand_kit with their choice, or with no kit "
            "if they want none. Other work doesn't need a brand."
        )
    if brand.mode == "unattended":
        return (
            "## Brand\n\n"
            "No Brand Kit was chosen for this run, and the workspace has several: "
            f"{_list_choices(brand.choices)}. Nobody is here to ask, so work without a brand "
            "and say so in your result."
        )
    if brand.mode == "none":
        return (
            "## Brand\n\n"
            "The person chose no brand for this conversation, so don't apply a Brand Kit. "
            "If they ask for one, call use_brand_kit."
        )
    return ""


def _render_kit(kit: AgentBrandKit) -> str:
    label = f'the "{kit.name}" master Brand Kit' if kit.is_master else f'the "{kit.name}" Brand Kit'
    lines = [
        "## Brand",
        "",
        f"This conversation uses {label}. Apply it to {_CREATIVE_WORK} unless the person asks "
        "otherwise. Call get_brand_kit for its rules and imagery style before creative work, "
        "or to see the other kits.",
    ]
    if kit.colours:
        lines.append(
            "Colours: "
            + "; ".join(f"{colour.name} {colour.hex} ({colour.role})" for colour in kit.colours)
        )
    if kit.fonts:
        lines.append(
            "Fonts: "
            + "; ".join(
                f"{font.family} ({font.role}"
                + (f", fallback {font.fallback})" if font.fallback else ")")
                for font in kit.fonts
            )
        )
    if kit.logos:
        lines.append(
            "Logo Files: "
            + "; ".join(f"{logo.file_id} ({logo.variant}, {logo.shape})" for logo in kit.logos)
        )
    if kit.voice.tone:
        lines.append(f"Voice: {kit.voice.tone}")
    if kit.voice.use:
        lines.append("Words to use: " + "; ".join(kit.voice.use))
    if kit.voice.avoid:
        lines.append("Words to avoid: " + "; ".join(kit.voice.avoid))
    return "\n".join(lines)


def _list_choices(choices: tuple[BrandKitChoice, ...]) -> str:
    return ", ".join(
        f"{choice.name} (master)" if choice.is_master else choice.name for choice in choices
    )
