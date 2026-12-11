import html as html_lib
import json
import struct
from pathlib import Path

import pytest

from banner_generator.renderer import RenderSpec, load_spec, render, render_html, resolve_template

EXAMPLES = Path(__file__).parents[1] / "examples" / "dtc"
EPISODE_SPECS = (
    "dtc-podcast-episode-card.json",
    "dtc-podcast-episode-spotify.json",
    "dtc-podcast-episode-two-guests-spotify.json",
    "dtc-podcast-episode-youtube.json",
    "dtc-podcast-episode-og.json",
)
GUEST = {"name": "Alexey Grigorev"}


def test_speakers_and_series_reach_the_template_as_escaped_values():
    speakers = [{"name": 'Ann "A" <O\'Neil>', "image_url": "https://example.test/a.jpg?x=1&y=2"}]
    page = render_html(
        resolve_template("dtc-podcast-episode"),
        {"title": "T & Q", "series": "DataTalks.Club · S2 E1", "speakers": speakers},
        1400,
        1400,
    )
    start = page.index('data-speakers="') + len('data-speakers="')
    assert json.loads(html_lib.unescape(page[start:page.index('"', start)])) == speakers
    assert 'data-title="T &amp; Q"' in page
    assert 'data-series="DataTalks.Club · S2 E1"' in page
    assert "${" not in page


def test_the_template_has_no_date_or_time_slot():
    template = resolve_template("dtc-podcast-episode")
    page = render_html(
        template,
        {"title": "T", "speakers": [GUEST], "date_label": "Tue 19 Jan 2021", "time_label": "17:00 CET"},
        1400,
        1400,
    )
    # A date or time in the spec reaches nothing: the template has no slot for it.
    assert "Tue 19 Jan 2021" not in page
    assert "17:00 CET" not in page
    definition = template.read_text()
    assert "${date_label}" not in definition and "${time_label}" not in definition
    assert "data-date" not in definition and "data-time" not in definition


def test_missing_fields_default_to_empty():
    page = render_html(resolve_template("dtc-podcast-episode"), {"title": "No guests"}, 1000, 1000)
    assert 'data-speakers="[]"' in page
    assert 'data-series=""' in page
    assert 'data-headline=""' in page


def test_dtc_podcast_episode_examples_cover_the_card_cover_and_landscape_canvases():
    sizes = set()
    for name in EPISODE_SPECS:
        spec = load_spec(EXAMPLES / name)
        assert spec.template == "dtc-podcast-episode"
        assert spec.data["title"] and spec.data["speakers"] and spec.data["series"]
        # An episode picture is never dated.
        assert "date_label" not in spec.data and "time_label" not in spec.data
        sizes.add(spec.viewport)
    assert sizes == {(1000, 1000), (1400, 1400), (1280, 720), (1200, 630)}


def test_dtc_podcast_episode_template_bundles_its_script_style_and_font():
    template = resolve_template("dtc-podcast-episode")
    for name in ("episode.js", "style.css", "assets/quicksand-latin-var.woff2"):
        assert (template.parent / name).is_file(), name
    script = (template.parent / "episode.js").read_text()
    assert "window.bannerReady" in script
    assert "crop" in script


def _browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    manager = sync_api.sync_playwright().start()
    try:
        return manager, manager.chromium.launch()
    except Exception as exc:  # Chromium is not installed in every environment (e.g. CI)
        manager.stop()
        pytest.skip(f"Chromium unavailable: {exc}")


def _evaluate(data, width, height, tmp_path, script):
    page_file = tmp_path / "page.html"
    page_file.write_text(render_html(resolve_template("dtc-podcast-episode"), data, width, height))
    manager, browser = _browser()
    try:
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(page_file.as_uri())
        report = page.evaluate("() => window.bannerReady")
        return report, page.evaluate(script)
    finally:
        browser.close()
        manager.stop()


# The smallest text on the canvas, in canvas pixels: a font size in design
# pixels times the scale the stage is drawn at.
SMALLEST_TEXT = """() => {
  const k = window.bannerScale;
  return Math.min(...[...document.querySelectorAll('body *')]
    .filter(e => e.childNodes.length && [...e.childNodes].some(c => c.nodeType === 3 && c.textContent.trim()))
    .map(e => parseFloat(getComputedStyle(e).fontSize) * k));
}"""


@pytest.mark.parametrize("name", EPISODE_SPECS)
def test_dtc_podcast_episode_text_fits_at_a_readable_size(name, tmp_path):
    spec = load_spec(EXAMPLES / name)
    report, smallest = _evaluate(spec.data, *spec.viewport, tmp_path, SMALLEST_TEXT)
    assert report and all(item["ok"] for item in report), report
    assert smallest >= 40


DRAWING = """() => {
  const box = (sel) => { const e = document.querySelector(sel); const r = e && e.getBoundingClientRect(); return r && {x: r.x, y: r.y, w: r.width, h: r.height}; };
  return {stage: box('.stage'), avatar: box('.avatar'), pill: box('.pill'), title: box('h1'),
          scale: window.bannerScale, width: innerWidth, height: innerHeight,
          text: document.body.innerText};
}"""


@pytest.mark.parametrize(
    ("width", "height", "shape"),
    [(1000, 1000, "square"), (1400, 1400, "square"), (3000, 3000, "square"), (1280, 720, "landscape"),
     (1200, 630, "landscape")],
)
def test_the_drawing_is_scaled_as_a_whole_to_the_canvas(width, height, shape, tmp_path):
    _, parts = _evaluate({"title": "Short title", "speakers": [GUEST], "series": "DataTalks.Club · S2 E1"},
                         width, height, tmp_path, DRAWING)
    # The drawing covers the canvas exactly, and is laid out at its own scale.
    assert (parts["stage"]["x"], parts["stage"]["y"]) == (0, 0)
    assert parts["stage"]["w"] == pytest.approx(width, abs=0.5)
    assert parts["stage"]["h"] == pytest.approx(height, abs=0.5)
    assert parts["scale"] == pytest.approx((height if shape == "landscape" else width) / (720 if shape == "landscape" else 1000))
    # The portrait keeps its share of the canvas on every size (44% of a square).
    if shape == "square":
        assert parts["avatar"]["w"] / width == pytest.approx(0.44, abs=0.01)


@pytest.mark.parametrize(("width", "height"), [(1000, 1000), (1400, 1400), (1280, 720)])
def test_the_rendered_png_has_exactly_the_requested_dimensions(width, height, tmp_path):
    manager, browser = _browser()  # skips where Chromium is not installed (e.g. CI)
    browser.close()
    manager.stop()
    output = tmp_path / "episode.png"
    render(RenderSpec(template="dtc-podcast-episode", output=output, format="png", width=width, height=height,
                      data={"title": "Short title", "speakers": [GUEST], "series": "DataTalks.Club · S2 E1"}))
    image = output.read_bytes()
    assert image.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack_from(">II", image, 16) == (width, height)


def test_no_date_or_time_is_drawn_even_when_the_spec_carries_one(tmp_path):
    _, text = _evaluate({"title": "Short title", "speakers": [GUEST], "series": "DataTalks.Club · S2 E1",
                         "date_label": "Tue 19 Jan 2021", "time_label": "17:00 CET"}, 1400, 1400, tmp_path,
                        "() => document.body.innerText")
    assert "Tue 19 Jan 2021" not in text
    assert "17:00 CET" not in text
    assert "2021" not in text
    assert "podcast" in text.lower()
    assert "DataTalks.Club · S2 E1" in text
    assert "Alexey Grigorev" in text


LINES = "() => [...document.querySelectorAll('h1 .nb')].map(e => e.getClientRects().length)"


@pytest.mark.parametrize(("width", "height"), [(1400, 1400), (1280, 720)])
def test_a_hyphenated_word_never_breaks_after_its_hyphen(width, height, tmp_path):
    report, lines = _evaluate({"title": "From Ad-Hoc SQL to AI Agents", "speakers": [GUEST],
                               "series": "DataTalks.Club · S26 E2"}, width, height, tmp_path, LINES)
    assert report and all(item["ok"] for item in report), report
    assert lines and all(count == 1 for count in lines)  # "Ad-Hoc" is one word on one line


def test_the_season_line_stays_on_one_line_inside_the_canvas(tmp_path):
    for width, height in ((1400, 1400), (1280, 720), (1200, 630)):
        _, box = _evaluate({"title": "Short title", "speakers": [GUEST], "series": "DataTalks.Club · S26 E2"},
                           width, height, tmp_path,
                           "() => { const r = document.querySelector('.series').getBoundingClientRect();"
                           " return {left: r.left, right: r.right, height: r.height}; }")
        assert box["left"] >= 0 and box["right"] <= width
        assert box["height"] < height / 10


def test_two_guests_are_named_and_an_episode_without_guests_keeps_the_pill(tmp_path):
    report, parts = _evaluate({"title": "Short title", "series": "DataTalks.Club · S2 E1",
                               "speakers": [{"name": "Ann Example"}, {"name": "Bo Example"}]},
                              1400, 1400, tmp_path, DRAWING)
    assert report and all(item["ok"] for item in report), report
    assert "Ann Example" in parts["text"] and "Bo Example" in parts["text"]
    assert "4 speakers" not in parts["text"]

    report, parts = _evaluate({"title": "Short title", "series": "DataTalks.Club · S2 E1", "speakers": []},
                              1400, 1400, tmp_path, DRAWING)
    assert "PODCAST" in parts["text"] and "DTC" in parts["text"]
    assert parts["avatar"]["w"] > 0  # a disc stands in for the missing portraits


def test_many_guests_are_counted_and_a_guest_without_a_portrait_gets_initials(tmp_path):
    speakers = [{"name": f"Guest {word}"} for word in ("One", "Two", "Three", "Four", "Five")]
    _, parts = _evaluate({"title": "Short title", "speakers": speakers}, 1400, 1400, tmp_path, DRAWING)
    assert "5 speakers" in parts["text"]
    assert "GO" in parts["text"]  # "Guest One" has no portrait: first and last initial


def test_a_long_title_falls_back_to_the_supplied_headline(tmp_path):
    title = ("Production AI Agents for Generative Media: Live Q&A with Mikhail Rozhkov, "
             "on memory, tools, guardrails and observability")
    _, headline = _evaluate({"title": title, "headline": "Production AI Agents for Generative Media",
                             "speakers": [GUEST], "series": "DataTalks.Club · S6 E3"}, 1400, 1400, tmp_path,
                            "() => document.querySelector('h1').textContent")
    assert headline == "Production AI Agents for Generative Media"
