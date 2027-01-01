"""Schema-v1 optional `print` section: the print profile the author chose.

A profile fixes trim and paper together (see `interior.spec`); PuzzlePress never
infers paper. Without this section a build uses the profile it is given (CLI
`--profile`, Studio's choice) or the default, exactly as before. With it, builds
use the authored profile and refuse a different explicit one, and the section is
part of the build identity, so changing paper makes the built interior, and the
cover sized from it, report out of date.

`margins` is optional and may set any side, in inches; the other sides keep the
profile's. Checked here against KDP's smallest margins and the room pages need;
the gutter a book's page count needs is checked when it is laid out. No margin is
ever widened or narrowed for the author.
"""

from dataclasses import dataclass, fields

from .errors import ValidationIssue
from .numeric import finite

# KDP's standard paperback sizes in inches, the default first. These and the profile
# identifiers match `interior.spec` (a test keeps them equal); they are listed here so
# validating a source never imports the PDF toolchain.
TRIM_NAMES = (
    "8.5x11",
    "5x8",
    "5.06x7.81",
    "5.25x8",
    "5.5x8.5",
    "6x9",
    "6.14x9.21",
    "6.69x9.61",
    "7x10",
    "7.44x9.69",
    "7.5x9.25",
    "8x10",
    "8.25x6",
    "8.25x8.25",
    "8.27x11.69",
    "8.5x8.5",
)
# White paper, cream paper, then both again for full bleed.
PROFILE_IDS = tuple(
    f"paperback-{trim}{paper}{bleed}"
    for bleed in ("", "-bleed")
    for trim in TRIM_NAMES
    for paper in ("", "-cream")
)
# Full-bleed profiles print past the trim; only coloring books have such pages.
BLEED_PROFILE_IDS = tuple(p for p in PROFILE_IDS if p.endswith("-bleed"))
# KDP's smallest margins and the smallest live area with page templates, in inches. They
# repeat `interior.spec` (a test keeps them equal), for the same reason as the names.
MIN_MARGIN = 0.25
MIN_MARGIN_WITH_BLEED = 0.375
MIN_INSIDE_MARGIN = 0.375  # Up to 150 pages; longer books need more.
MIN_LIVE_AREA = 3.0
MARGIN_DECIMALS = 3


def profile_names() -> str:
    """How profiles are written, instead of a list of all of them."""
    return (
        "paperback- and a size, such as paperback-6x9; add -cream for cream paper, then "
        f"-bleed for full-bleed coloring pages. Sizes in inches: {', '.join(TRIM_NAMES)}."
    )


def unknown_profile(profile: object) -> str:
    return f"Unknown print profile {profile!r}. Use {profile_names()}"


@dataclass(frozen=True)
class PageMargins:
    """Margins in inches; None keeps the print profile's. Inside is the binding edge."""

    inside: float | None = None
    outside: float | None = None
    top: float | None = None
    bottom: float | None = None

    def to_dict(self) -> dict[str, float]:
        sides = {side.name: getattr(self, side.name) for side in fields(self)}
        return {name: value for name, value in sides.items() if value is not None}


@dataclass(frozen=True)
class PrintSettings:
    profile: str
    margins: PageMargins | None = None

    def to_dict(self) -> dict[str, object]:
        data: dict[str, object] = {"profile": self.profile}
        if self.margins is not None:
            data["margins"] = self.margins.to_dict()
        return data


def profile_size(profile: str) -> tuple[float, float]:
    """The width and height in inches that a profile's name states."""
    width, height = profile.split("-")[1].split("x")
    return float(width), float(height)


def profile_margins(profile: str) -> dict[str, float]:
    """PuzzlePress's own margins for a profile, in inches.

    The 0.75 in inside margin meets KDP's gutter up to 700 pages. Pages under 8 in wide
    or tall have 0.5 in at the top and bottom, so they keep usable height.
    """
    ends = 0.5 if min(profile_size(profile)) < 8 else 0.625
    return {"inside": 0.75, "outside": 0.5, "top": ends, "bottom": ends}


def _margins(value: object, profile: str) -> tuple[PageMargins | None, list[ValidationIssue]]:
    path = "print.margins"
    if not isinstance(value, dict):
        return None, [ValidationIssue(path, "type", "Expected a mapping.")]
    sides = [side.name for side in fields(PageMargins)]
    issues = [
        ValidationIssue(f"{path}.{key}", "unknown_field", "Unknown field.")
        for key in sorted(str(k) for k in value)
        if key not in sides
    ]
    bleed = profile in BLEED_PROFILE_IDS
    chosen: dict[str, float] = {}
    for side in sides:
        if side not in value:
            continue
        raw = value[side]
        if not isinstance(raw, int | float) or isinstance(raw, bool) or not finite(raw):
            issues.append(ValidationIssue(f"{path}.{side}", "number", "Expected inches."))
            continue
        if round(raw, MARGIN_DECIMALS) != raw:
            message = f"Use at most {MARGIN_DECIMALS} decimals."
            issues.append(ValidationIssue(f"{path}.{side}", "decimals", message))
            continue
        least, when = MIN_MARGIN, ""
        if side == "inside":
            least, when = MIN_INSIDE_MARGIN, ", and more in a book of over 150 pages"
        elif bleed:
            least, when = MIN_MARGIN_WITH_BLEED, " on a page with bleed"
        if raw < least:
            message = f"The {side} margin is {raw:g} in. KDP needs at least {least:g} in{when}."
            issues.append(ValidationIssue(f"{path}.{side}", "margin_too_small", message))
            continue
        chosen[side] = float(raw)
    if issues or not chosen:
        return None, issues
    all_sides = profile_margins(profile) | chosen
    width, height = profile_size(profile)
    across = round(width - all_sides["inside"] - all_sides["outside"], 4)
    down = round(height - all_sides["top"] - all_sides["bottom"], 4)
    if min(across, down) < MIN_LIVE_AREA:
        message = (
            f"These margins leave {across:g} x {down:g} in of the {width:g} x {height:g} in "
            f"page. Pages need at least {MIN_LIVE_AREA:g} x {MIN_LIVE_AREA:g} in."
        )
        return None, [ValidationIssue(path, "live_area_too_small", message)]
    return PageMargins(**chosen), []


def validate_print(value: object) -> tuple[PrintSettings | None, tuple[ValidationIssue, ...]]:
    if not isinstance(value, dict):
        return None, (ValidationIssue("print", "type", "Expected a mapping."),)
    issues = [
        ValidationIssue(f"print.{key}", "unknown_field", "Unknown field.")
        for key in sorted(str(k) for k in value)
        if key not in ("profile", "margins")
    ]
    profile = value.get("profile")
    if "profile" not in value:
        issues.append(ValidationIssue("print.profile", "required", "Required field is missing."))
    elif profile not in PROFILE_IDS:
        issues.append(
            ValidationIssue("print.profile", "unsupported_profile", unknown_profile(profile))
        )
    if issues:
        return None, tuple(issues)
    assert isinstance(profile, str)
    margins = None
    if "margins" in value:
        margins, problems = _margins(value["margins"], profile)
        if problems:
            return None, tuple(problems)
    return PrintSettings(profile, margins), ()


def chosen_profile(authored: PrintSettings | None, requested: str | None) -> str | None:
    """The profile a build uses: the authored one, or the requested one when the book
    has none. A requested profile that differs from the authored one raises
    `ProfileConflict`; None means the caller's own default applies."""
    if authored is None:
        return requested
    if requested is not None and requested != authored.profile:
        raise ProfileConflict(authored.profile, requested)
    return authored.profile


class ProfileConflict(Exception):
    def __init__(self, authored: str, requested: str) -> None:
        self.authored = authored
        self.requested = requested
        super().__init__(
            f"This book's print settings choose {authored}; {requested} was requested. "
            "Change print.profile in the book settings instead."
        )
