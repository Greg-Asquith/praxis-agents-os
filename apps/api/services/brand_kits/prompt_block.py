# apps/api/services/brand_kits/prompt_block.py

"""Render the run's Brand Kit, or the question to ask, as the `brand` prompt block."""

from collections.abc import Sequence

from services.agents.runtime.prompt import BRAND_PROMPT_BUDGET
from services.brand_kits.domain import AgentBrandKit, BrandKitChoice, RunBrand

_CREATIVE_WORK = "charts, videos, images, documents, presentations, pages, and ad copy"
_CLIPPED = "... [rest in get_brand_kit]"


def render_brand_block(brand: RunBrand) -> str:
    """Empty when the workspace has no confirmed kits. Never longer than the block's budget."""
    if not brand.choices:
        return ""
    if brand.kit is not None:
        return _render_kit(brand.kit)
    if brand.mode == "ask":
        # The instruction comes first, so a long list of kits can't push it out.
        return _with_choices(
            "## Brand\n\n"
            "This workspace has several Brand Kits and this conversation hasn't chosen one. "
            f"Before your first creative step ({_CREATIVE_WORK}), ask the person which brand "
            "to use, and don't guess. Then call use_brand_kit with their choice, or with no kit "
            "if they want none. Other work doesn't need a brand.",
            brand.choices,
        )
    if brand.mode == "unattended":
        return _with_choices(
            "## Brand\n\n"
            "No Brand Kit was chosen for this run, and the workspace has several. Nobody is "
            "here to ask, so work without a brand and say so in your result.",
            brand.choices,
        )
    if brand.mode == "none":
        return (
            "## Brand\n\n"
            "The person chose no brand for this conversation, so don't apply a Brand Kit. "
            "If they ask for one, call use_brand_kit."
        )
    return ""


def _with_choices(instruction: str, choices: tuple[BrandKitChoice, ...]) -> str:
    names = [
        f"{_plain(choice.name)} (master)" if choice.is_master else _plain(choice.name)
        for choice in choices
    ]
    limit = BRAND_PROMPT_BUDGET - len(instruction) - 1
    return f"{instruction}\n{_capped_line('Brand Kits', names, limit=limit)}"


def _render_kit(kit: AgentBrandKit) -> str:
    kind = "master Brand Kit" if kit.is_master else "Brand Kit"
    intro = (
        "## Brand\n\n"
        f'This conversation uses the "{_plain(kit.name)}" {kind}. Apply it to {_CREATIVE_WORK} '
        "unless the person asks otherwise. Call get_brand_kit for its rules and imagery style "
        "before creative work, or to see the other kits."
    )
    sections: list[tuple[str, list[str]]] = [
        (
            "Colours",
            [f"{_plain(colour.name)} {colour.hex} ({colour.role})" for colour in kit.colours],
        ),
        (
            "Fonts",
            [
                f"{_plain(font.family)} ({font.role}"
                + (f", fallback {_plain(font.fallback)})" if font.fallback else ")")
                for font in kit.fonts
            ],
        ),
        ("Logo Files", [f"{logo.file_id} ({logo.variant}, {logo.shape})" for logo in kit.logos]),
        ("Voice", [_plain(kit.voice.tone)] if kit.voice.tone else []),
        ("Words to use", [_plain(item) for item in kit.voice.use]),
        ("Words to avoid", [_plain(item) for item in kit.voice.avoid]),
    ]
    sections = [section for section in sections if section[1]]
    lines = [intro]
    left = BRAND_PROMPT_BUDGET - len(intro)
    for index, (label, items) in enumerate(sections):
        # An even share of what's left, so a long section can't push out the ones after it.
        limit = left // (len(sections) - index) - 1
        line = (
            _clipped(f"Voice: {items[0]}", limit=limit)
            if label == "Voice"
            else _capped_line(label, items, limit=limit)
        )
        lines.append(line)
        left -= len(line) + 1
    return "\n".join(lines)


def _capped_line(label: str, items: Sequence[str], *, limit: int) -> str:
    """As many items as fit in `limit` characters, then how many more get_brand_kit has."""
    line = f"{label}: "
    for index, item in enumerate(items):
        addition = ("; " if index else "") + item
        # The last item needs no room for the pointer after it.
        reserve = len(_more(len(items))) if index < len(items) - 1 else 0
        if len(line) + len(addition) + reserve > limit:
            return line.rstrip() + _more(len(items) - index)
        line += addition
    return line


def _more(count: int) -> str:
    return f" [+{count} more: call get_brand_kit]"


def _clipped(line: str, *, limit: int) -> str:
    if len(line) <= limit:
        return line
    return line[: limit - len(_CLIPPED)].rstrip() + _CLIPPED


def _plain(text: str) -> str:
    # A kit's own text stays on its line, so it can't add headings or lines to the prompt.
    return " ".join(text.split())
