"""Terminal adapter for `book profiles`: the page sizes and papers a book can use."""

import argparse
import json

PROFILE_HELP = (
    "Print profile, such as paperback-6x9 or paperback-6x9-cream (default "
    "paperback-8.5x11); `puzzlepress book profiles` lists every size"
)


def add_profiles_action(actions: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    profiles = actions.add_parser(
        "profiles", help="List the page sizes and papers a book can be printed on"
    )
    profiles.add_argument("--json", action="store_true", help="Print every profile as data")


def run_profiles(args: argparse.Namespace) -> int:
    # Imported here so other commands never load the PDF toolchain for this list.
    from .interior.spec import BLEED_ENGINES, KDP, PROFILES, Paper, to_inches

    most = KDP.max_pages_for
    if args.json:
        listed = [
            {
                "id": spec.profile_id,
                "trim_in": list(spec.trim.inches),
                "paper": spec.paper.value,
                "bleed": spec.bleed,
                "margins_in": {
                    side: round(to_inches(getattr(spec.margins, side)), 4)
                    for side in ("inside", "outside", "top", "bottom")
                },
                "pages": [KDP.min_pages, most(spec.trim.name, spec.paper)],
                "engines": list(BLEED_ENGINES) if spec.bleed else ["word_search", "coloring"],
            }
            for spec in PROFILES.values()
        ]
        print(json.dumps({"profiles": listed}, ensure_ascii=True, indent=2))
        return 0
    row = "{:<15}  {:<22}  {:<27}  {:<8}  {:<8}".format
    print(row("Page size", "Profile", "Margins (inches)", "Pages", "Pages").rstrip())
    print(row("", "", "inside/outside/top/bottom", "on white", "on cream").rstrip())
    for spec in PROFILES.values():
        if spec.bleed or spec.paper is not Paper.WHITE:
            continue
        m = spec.margins
        margins = " / ".join(
            f"{to_inches(side):g}" for side in (m.inside, m.outside, m.top, m.bottom)
        )
        limits = (f"{KDP.min_pages}-{most(spec.trim.name, paper)}" for paper in Paper)
        size = spec.trim.name.replace("x", " x ") + " in"
        print(row(size, spec.profile_id, margins, *limits).rstrip())
    print(
        "\nAdd -cream for cream paper, then -bleed for a coloring book whose drawings run off "
        "the page:\npaperback-6x9, paperback-6x9-cream, paperback-6x9-bleed, "
        "paperback-6x9-cream-bleed."
    )
    return 0
