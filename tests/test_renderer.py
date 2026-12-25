import json
from pathlib import Path

import pytest

from banner_generator.renderer import (
    SIZES,
    MissingTemplateData,
    RenderSpec,
    load_spec,
    output_format,
    render_html,
    resolve_template,
)

DTC_EXAMPLE_SPECS = (
    "dtc-event-webinar-luma.json",
    "dtc-event-webinar-og.json",
    "dtc-event-webinar-youtube.json",
    "dtc-event-podcast-luma.json",
    "dtc-event-podcast-og.json",
    "dtc-event-podcast-youtube.json",
    "dtc-event-workshop-luma.json",
    "dtc-event-workshop-og.json",
    "dtc-event-workshop-youtube.json",
    "dtc-article-preview.json",
    "dtc-book-preview.json",
    "dtc-course-preview.json",
)


def test_load_spec_supports_inline_data(tmp_path: Path):
    spec_path = tmp_path / "card.json"
    spec_path.write_text(
        """
        {
          "template": "dtc-social",
          "size": "og",
          "format": "jpeg",
          "quality": 90,
          "output": "output/card.png",
          "title": "Ship It",
          "label": "Workshop"
        }
        """
    )

    spec = load_spec(spec_path)

    assert spec == RenderSpec(
        template="dtc-social",
        output=Path("output/card.png"),
        size="og",
        format="jpeg",
        quality=90,
        data={"title": "Ship It", "label": "Workshop"},
        width=None,
        height=None,
    )


def test_resolve_template_finds_bundled_template():
    path = resolve_template("dtc-social")

    assert path.name == "template.html"
    assert path.parent.name == "dtc-social"
    assert path.exists()


def test_luma_size_matches_the_public_event_artwork_contract():
    spec = RenderSpec(template="dtc-social", output=Path("card.png"), size="luma")

    assert spec.viewport == (1000, 1000)


def test_certificate_size_matches_the_certificate_generator_contract():
    spec = load_spec(
        Path(__file__).parents[1] / "examples/certificates/ai-hero-certificate.json"
    )

    assert spec.size == "certificate"
    assert spec.viewport == (1536, 1024)


def test_zoomcamp_certificate_uses_the_source_canvas_and_lead_signature():
    examples_dir = Path(__file__).parents[1] / "examples/certificates"
    spec = load_spec(examples_dir / "dtc-data-engineering-zoomcamp-certificate.json")

    assert spec.template == "dtc-zoomcamp-certificate"
    assert spec.size == "zoomcamp-certificate"
    assert spec.viewport == (1920, 1080)

    template = resolve_template(spec.template)
    html = render_html(template, spec.data or {}, *spec.viewport)

    assert "Data Engineering Zoomcamp" in html
    assert "Lead instructor" in html
    assert "assets/alexey-signature.svg" in html
    assert "signature-ankush" not in html
    assert "signature-sejal" not in html
    assert "signature-victoria" not in html

    css = template.with_name("style.css").read_text()
    assert 'url("assets/background.png")' in css
    assert 'url("assets/main-deco.svg")' in css
    assert (template.parent / "assets/background.png").is_file()
    assert (template.parent / "assets/main-deco.svg").is_file()


def test_cohort_certificate_prints_only_the_instructor_it_is_given():
    spec = load_spec(
        Path(__file__).parents[1] / "examples/certificates/dtc-cohort-certificate.json"
    )
    template = resolve_template(spec.template)
    data = {
        **(spec.data or {}),
        "instructor_name": "Sam Rivera",
        "instructor_title": "Instructor",
        "signature": "data:image/png;base64,AAAA",
    }
    html = render_html(template, data, *spec.viewport)
    assert 'src="data:image/png;base64,AAAA"' in html
    assert "Sam Rivera signature" in html
    assert "<p>Instructor</p>" in html
    assert "alexey-signature" not in html
    assert "ivan-signature" not in html
    assert "${" not in html


@pytest.mark.parametrize("field", ["instructor_name", "instructor_title", "signature", "name"])
def test_cohort_certificate_refuses_to_render_without_its_data(field):
    spec = load_spec(
        Path(__file__).parents[1] / "examples/certificates/dtc-cohort-certificate.json"
    )
    template = resolve_template(spec.template)
    with pytest.raises(MissingTemplateData, match=field):
        render_html(template, {**(spec.data or {}), field: " "}, *spec.viewport)


def test_ai_buildcamp_certificate_is_resolvable_and_uses_buildcamp_copy():
    example = Path(__file__).parents[1] / "examples/certificates/ai-buildcamp-certificate.json"
    spec = load_spec(example)
    template = resolve_template(spec.template)
    html = render_html(template, spec.data or {}, *spec.viewport)

    assert spec.template == "ai-buildcamp-certificate"
    assert spec.viewport == (1536, 1024)
    assert '<div class="workshop">AI Engineering Buildcamp</div>' in html
    assert "From RAG to Agents" not in html
    assert "Lead instructor" in html
    assert "assets/alexey-signature-white.svg" in html


def test_example_specs_declare_a_named_or_explicit_canvas():
    examples_dir = Path(__file__).parents[1] / "examples"

    for path in sorted(examples_dir.rglob("*.json")):
        payload = json.loads(path.read_text())
        if "template" not in payload:
            continue

        has_named_size = "size" in payload
        has_width = "width" in payload
        has_height = "height" in payload
        assert has_width == has_height, path
        assert has_named_size or has_width, path

        if has_named_size:
            assert payload["size"] in SIZES, path
        if has_width:
            assert isinstance(payload["width"], int) and payload["width"] > 0, path
            assert isinstance(payload["height"], int) and payload["height"] > 0, path


def test_dtc_social_template_contains_the_public_brand_and_data_slots():
    template = resolve_template("dtc-social")

    assert template.parent.name == "dtc-social"
    assert (template.parent / "style.css").is_file()
    assert (template.parent / "assets" / "quicksand-latin-var.woff2").is_file()
    logo = template.parents[1] / "shared" / "logo_main.svg"
    assert logo.is_file()
    assert '../shared/logo_main.svg' in template.read_text()

    html = render_html(
        template,
        {
            "brand": "DataTalks.Club",
            "kind": "Webinar",
            "title": "A <safe> title",
            "meta_primary": "Mon 31 Aug",
            "meta_secondary": "17:00 CEST",
        },
        1000,
        1000,
    )

    assert 'class="poster"' in html
    assert "DataTalks.Club" in html
    assert "A &lt;safe&gt; title" in html
    assert "Mon 31 Aug" in html
    assert "17:00 CEST" in html


def test_dtc_example_specs_cover_the_published_size_contracts():
    examples_dir = Path(__file__).parents[1] / "examples"

    for filename in DTC_EXAMPLE_SPECS:
        spec = load_spec(examples_dir / "dtc" / filename)

        assert spec.template == "dtc-social"
        assert spec.data["brand"] == "DataTalks.Club"

    luma_specs = [
        load_spec(examples_dir / "dtc" / filename)
        for filename in DTC_EXAMPLE_SPECS
        if "luma" in filename
    ]
    assert luma_specs
    assert {spec.viewport for spec in luma_specs} == {(1000, 1000)}
    assert load_spec(examples_dir / "dtc" / "dtc-event-webinar-og.json").viewport == (1200, 630)
    assert load_spec(examples_dir / "dtc" / "dtc-event-webinar-youtube.json").viewport == (1280, 720)


def test_render_html_escapes_user_content(tmp_path: Path):
    template = tmp_path / "template.html"
    template.write_text("<h1>${title}</h1><p>${width}x${height}</p>")

    html = render_html(template, {"title": "<script>alert(1)</script>"}, 1200, 630)

    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "1200x630" in html


def test_render_html_adds_base_url_for_relative_assets(tmp_path: Path):
    template = tmp_path / "template.html"
    template.write_text("<!doctype html><html><head></head><body></body></html>")

    html = render_html(template, {}, 1200, 630)

    assert f'<base href="{tmp_path.as_uri()}/">' in html


def test_render_html_accepts_image_urls_and_raw_base64(tmp_path: Path):
    template = tmp_path / "template.html"
    template.write_text('<img src="${image_url}">')

    url_html = render_html(
        template,
        {"image_url": "https://cdn.example.test/avatar.png"},
        1200,
        630,
    )
    base64_html = render_html(
        template,
        {"image_base64": "  ZmFrZQ==\n"},
        1200,
        630,
    )

    assert 'src="https://cdn.example.test/avatar.png"' in url_html
    assert 'src="data:image/png;base64,ZmFrZQ=="' in base64_html


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("card.png", "png"),
        ("card.jpg", "jpeg"),
        ("card.jpeg", "jpeg"),
        ("card.pdf", "pdf"),
    ],
)
def test_output_format_infers_from_extension(output: str, expected: str):
    spec = RenderSpec(template="dtc-social", output=Path(output))

    assert output_format(spec) == expected


def test_output_format_prefers_explicit_format():
    spec = RenderSpec(template="dtc-social", output=Path("card.bin"), format="pdf")

    assert output_format(spec) == "pdf"
