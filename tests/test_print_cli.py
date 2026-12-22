"""`puzzlepress book profiles` and what a build says about the page it printed on."""

import json
from pathlib import Path

import pytest
from coloring_helpers import composed_coloring_book

from puzzlepress.cli import main
from puzzlepress.interior.spec import PROFILES
from tests.helpers import DEMO


def test_profiles_lists_each_size_once_with_margins_and_page_limits(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["book", "profiles"]) == 0
    lines = capsys.readouterr().out.splitlines()
    rows = [line.split("  ") for line in lines if "paperback-" in line and line[0].isdigit()]
    assert len(rows) == 16 and rows[0][0] == "8.5 x 11 in"
    six = next(line for line in lines if line.startswith("6 x 9 in"))
    assert "paperback-6x9 " in six and "0.75 / 0.5 / 0.5 / 0.5" in six
    assert "24-828" in six and "24-776" in six
    # The paper and bleed forms are explained instead of listed 48 more times.
    assert "paperback-6x9-cream-bleed" in lines[-1] or "paperback-6x9-cream-bleed" in lines[-2]


def test_profiles_as_data_names_every_profile(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["book", "profiles", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)["profiles"]
    assert [entry["id"] for entry in listed] == list(PROFILES)
    cream = next(entry for entry in listed if entry["id"] == "paperback-8.27x11.69-cream")
    assert cream == {
        "id": "paperback-8.27x11.69-cream",
        "trim_in": [8.27, 11.69],
        "paper": "cream",
        "bleed": False,
        "margins_in": {"inside": 0.75, "outside": 0.5, "top": 0.625, "bottom": 0.625},
        "pages": [24, 730],
        "engines": ["word_search", "coloring"],
    }
    bleed = next(entry for entry in listed if entry["id"] == "paperback-6x9-bleed")
    assert bleed["bleed"] is True and bleed["engines"] == ["coloring"]


def test_an_unknown_profile_names_the_sizes_instead_of_every_profile(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["book", "build", str(DEMO), "--profile", "a5", "--output", str(tmp_path / "out")])
    said = capsys.readouterr().err
    assert code == 1 and "[unsupported_profile]" in said
    assert "8.27x11.69" in said and "-cream" in said and "paperback-8x10-cream" not in said
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("profile", "bleed"), [("paperback-6x9", "no bleed"), ("paperback-6x9-bleed", "full bleed")]
)
def test_a_build_says_whether_its_pages_bleed(
    profile: str, bleed: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    book = composed_coloring_book(tmp_path / "book", 1)
    out = tmp_path / "out"
    main(["book", "build", str(book), "--profile", profile, "--output", str(out), "--no-report"])
    assert f"trim 6x9 in, {bleed} |" in capsys.readouterr().out
