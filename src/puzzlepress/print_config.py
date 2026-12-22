"""Schema-v1 optional `print` section: the print profile the author chose.

A profile fixes trim and paper together (see `interior.spec`); PuzzlePress never
infers paper. Without this section a build uses the profile it is given (CLI
`--profile`, Studio's choice) or the default, exactly as before. With it, builds
use the authored profile and refuse a different explicit one, and the section is
part of the build identity, so changing paper makes the built interior, and the
cover sized from it, report out of date.
"""

from dataclasses import dataclass

from .errors import ValidationIssue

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


def profile_names() -> str:
    """How profiles are written, instead of a list of all of them."""
    return (
        "paperback- and a size, such as paperback-6x9; add -cream for cream paper, then "
        f"-bleed for full-bleed coloring pages. Sizes in inches: {', '.join(TRIM_NAMES)}."
    )


def unknown_profile(profile: object) -> str:
    return f"Unknown print profile {profile!r}. Use {profile_names()}"


@dataclass(frozen=True)
class PrintSettings:
    profile: str

    def to_dict(self) -> dict[str, object]:
        return {"profile": self.profile}


def validate_print(value: object) -> tuple[PrintSettings | None, tuple[ValidationIssue, ...]]:
    if not isinstance(value, dict):
        return None, (ValidationIssue("print", "type", "Expected a mapping."),)
    issues = [
        ValidationIssue(f"print.{key}", "unknown_field", "Unknown field.")
        for key in sorted(str(k) for k in value)
        if key != "profile"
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
    return PrintSettings(profile), ()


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
