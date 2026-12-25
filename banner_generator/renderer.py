from __future__ import annotations

import html
import json
import logging
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Any

from banner_generator.browser import chromium_page

logger = logging.getLogger(__name__)

DEFAULT_SIZE = "og"
SIZES = {
    "og": (1200, 630),
    "youtube": (1280, 720),
    "meetup": (1200, 675),
    "certificate": (1536, 1024),
    "zoomcamp-certificate": (1920, 1080),
    "wide": (1600, 900),
    "square": (1080, 1080),
    "luma": (1000, 1000),
    "linkedin": (1200, 627),
}


@dataclass(frozen=True)
class RenderSpec:
    template: str
    output: Path
    size: str = DEFAULT_SIZE
    format: str | None = None
    quality: int | None = None
    data: dict[str, Any] | None = None
    width: int | None = None
    height: int | None = None

    @property
    def viewport(self) -> tuple[int, int]:
        if self.width and self.height:
            return self.width, self.height
        return SIZES[self.size]


def load_spec(path: Path) -> RenderSpec:
    payload = json.loads(path.read_text())
    data = payload.get("data", {})
    known_keys = {"template", "output", "size", "format", "quality", "width", "height", "data"}
    inline_data = {key: value for key, value in payload.items() if key not in known_keys}
    data = {**data, **inline_data}

    return RenderSpec(
        template=payload["template"],
        output=Path(payload["output"]),
        size=payload.get("size", DEFAULT_SIZE),
        format=payload.get("format"),
        quality=payload.get("quality"),
        data=data,
        width=payload.get("width"),
        height=payload.get("height"),
    )


def _image_source(data: dict[str, Any]) -> str:
    """Return an image source accepted by an HTML ``img`` element.

    ``image_url`` remains the public template slot and accepts normal URLs or
    complete data URLs. ``image_base64`` is an API-only convenience alias for
    raw PNG base64; it is useful when the rendering boundary cannot access the
    network.
    """
    image_url = data.get("image_url")
    if image_url not in (None, ""):
        return str(image_url).strip()

    image_base64 = data.get("image_base64")
    if image_base64 in (None, ""):
        return "about:blank"

    encoded = re.sub(r"\s+", "", str(image_base64))
    if encoded.startswith("data:"):
        return encoded
    return f"data:image/png;base64,{encoded}"


# Data a template must be given by the caller. The Zoomcamp certificate once had its
# instructor's signature baked in, and 52 certificates of another instructor's course went
# out with it (24 Dec 2026), so these fields never fall back to a default.
REQUIRED_DATA = {
    "dtc-cohort-certificate": (
        "name",
        "course_name",
        "dates",
        "certificate_id",
        "certificate_url",
        "qr",
        "instructor_name",
        "instructor_title",
        "signature",
    ),
}


class MissingTemplateData(ValueError):
    """The caller left out data the template refuses to guess."""


def check_required_data(template_path: Path, data: dict[str, Any]) -> None:
    template = template_path.parent.name
    missing = [
        key for key in REQUIRED_DATA.get(template, ()) if not str(data.get(key) or "").strip()
    ]
    if missing:
        raise MissingTemplateData(f"{template} requires: {', '.join(missing)}")


def render_html(template_path: Path, data: dict[str, Any], width: int, height: int) -> str:
    check_required_data(template_path, data)
    template = Template(template_path.read_text())
    # Lists and objects (e.g. the dtc-event-speaker ``speakers``) reach the
    # template as JSON, so template scripts can read them from an escaped
    # data attribute.
    values = {
        key: html.escape(
            json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else str(value),
            quote=True,
        )
        for key, value in data.items()
        if value is not None
    }
    values["width"] = str(width)
    values["height"] = str(height)
    values.setdefault("label", "")
    values.setdefault("title", "")
    values.setdefault("subtitle", "")
    values.setdefault("meta", "")
    values.setdefault("datetime", "")
    values.setdefault("speaker", "")
    values.setdefault("format", "ONLINE")
    values.setdefault("brand", "AI Shipping Labs")
    values.setdefault("accent", "Ship real things with AI")
    values.setdefault("kind", "Content")
    values.setdefault("kicker", "Build, ship, and learn with practical AI projects.")
    values.setdefault("meta_primary", "")
    values.setdefault("meta_secondary", "")
    values.setdefault("footer", "aishippinglabs.com")
    values.setdefault("title_size", "78")
    values.setdefault("subtitle_size", "30")
    values.setdefault("tag_one", "Build")
    values.setdefault("tag_two", "Ship")
    values.setdefault("tag_three", "Learn")
    values.setdefault("step_one", "Learn the pattern")
    values.setdefault("step_two", "Build the workflow")
    values.setdefault("step_three", "Ship the artifact")
    values.setdefault("stat_label", "Format")
    values.setdefault("stat_value", f"{width}x{height}")
    values.setdefault("name", "Jane Doe")
    values.setdefault("variant", "webinar")
    values.setdefault("channel", "og")
    values.setdefault("speakers", "[]")
    values.setdefault("headline", "")
    values.setdefault("sponsor", "")
    values.setdefault("series", "")
    values.setdefault("authors", "[]")
    values.setdefault("reading_time", "")
    values.setdefault("tone", "")
    values.setdefault("picture", "")
    values.setdefault("date_label", "")
    values.setdefault("time_label", "")
    values.setdefault("theme", "light")
    cover_image = str(data.get("cover_image_url") or "").strip()
    values["cover_image_url"] = html.escape(cover_image, quote=True)
    values["cover_image_class"] = "has-book-cover" if cover_image else ""
    course_image = str(data.get("course_image_url") or "").strip()
    dark_course_image = str(data.get("course_image_dark_url") or course_image).strip()
    values["course_image_url"] = html.escape(course_image, quote=True)
    values["course_image_dark_url"] = html.escape(dark_course_image, quote=True)
    values["course_image_class"] = "has-course-image" if course_image else ""
    values.setdefault("person", "")
    values.setdefault("person_role", "DataTalks.Club")
    values.setdefault("person_initials", "DTC")
    values.setdefault("meta_tertiary", "Free · Online")
    values["image_url"] = html.escape(_image_source(data), quote=True)
    values.setdefault("course_name", "7-Day AI Agents Crash-Course")
    values.setdefault("dates", "2026")
    values.setdefault("course_url", "https://aishippinglabs.com/courses/aihero")
    values.setdefault("certificate_id", "example")
    values.setdefault("certificate_url", "#")
    values.setdefault("qr", "assets/test-qr.svg")
    html_text = template.safe_substitute(values)
    base_href = f"{template_path.parent.resolve().as_uri()}/"
    return html_text.replace("<head>", f'<head>\n  <base href="{base_href}">', 1)


def resolve_template(name_or_path: str, template_dir: Path | None = None) -> Path:
    raw_path = Path(name_or_path)
    if raw_path.exists():
        return raw_path

    candidates = []
    if template_dir:
        candidates.append(template_dir / name_or_path)
        candidates.append(template_dir / f"{name_or_path}.html")
        candidates.append(template_dir / name_or_path / "template.html")

    bundled_dir = Path(__file__).parent / "templates"
    candidates.append(bundled_dir / name_or_path)
    candidates.append(bundled_dir / f"{name_or_path}.html")
    candidates.append(bundled_dir / name_or_path / "template.html")

    for candidate in candidates:
        if candidate.is_file():
            return candidate

    raise FileNotFoundError(f"Template not found: {name_or_path}")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "banner"


def output_format(spec: RenderSpec) -> str:
    if spec.format:
        format_name = spec.format.lower()
    else:
        suffix = spec.output.suffix.lower().lstrip(".")
        format_name = "jpeg" if suffix in {"jpg", "jpeg"} else suffix

    if format_name not in {"png", "jpeg", "pdf"}:
        raise ValueError(f"Unsupported output format: {format_name or '(missing)'}")

    return format_name


READY_JS = "() => window.bannerReady ? Promise.resolve(window.bannerReady).then(() => true) : true"


def wait_until_ready(page: Any) -> None:
    """Let templates that lay out or fit text in a script finish first.

    A template may set ``window.bannerReady`` to a promise (fonts loaded, text
    fitted); the screenshot waits for it. Templates without it are unaffected.
    """
    page.evaluate(READY_JS)


def render(
    spec: RenderSpec,
    *,
    template_dir: Path | None = None,
    html_output: Path | None = None,
) -> Path:
    width, height = spec.viewport
    template_path = resolve_template(spec.template, template_dir=template_dir)
    html_text = render_html(template_path, spec.data or {}, width, height)

    output = spec.output
    output.parent.mkdir(parents=True, exist_ok=True)

    if html_output:
        html_output.parent.mkdir(parents=True, exist_ok=True)
        html_output.write_text(html_text)

    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as tmp_file:
        tmp_file.write(html_text)
        tmp_path = Path(tmp_file.name)

    try:
        with chromium_page(
            viewport={"width": width, "height": height}, device_scale_factor=1
        ) as page:
            page.goto(tmp_path.as_uri())
            wait_until_ready(page)
            format_name = output_format(spec)

            if format_name == "pdf":
                page.pdf(
                    path=str(output),
                    width=f"{width}px",
                    height=f"{height}px",
                    print_background=True,
                    margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
                )
            else:
                screenshot_args: dict[str, Any] = {
                    "path": str(output),
                    "type": format_name,
                    "full_page": False,
                }
                if format_name == "jpeg" and spec.quality:
                    screenshot_args["quality"] = spec.quality
                page.screenshot(**screenshot_args)
    except Exception:
        free_mib = shutil.disk_usage(tmp_path.parent).free // (1024 * 1024)
        # Keep the filesystem reading alongside Chromium errors in the Lambda logs.
        logger.warning("Free render temporary space after Chromium cleanup: %d MiB", free_mib)
        raise
    finally:
        tmp_path.unlink(missing_ok=True)

    return output


def render_png(
    spec: RenderSpec,
    *,
    template_dir: Path | None = None,
    html_output: Path | None = None,
) -> Path:
    png_spec = RenderSpec(
        template=spec.template,
        output=spec.output,
        size=spec.size,
        format="png",
        quality=spec.quality,
        data=spec.data,
        width=spec.width,
        height=spec.height,
    )
    return render(png_spec, template_dir=template_dir, html_output=html_output)
