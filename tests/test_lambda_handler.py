from pathlib import Path

import pytest

from banner_generator import lambda_handler


def test_spec_from_event_supports_data_and_inline_fields(tmp_path: Path):
    event = {
        "template": "asl-content-card",
        "format": "png",
        "size": "og",
        "data": {"title": "From data"},
        "kind": "Article",
    }

    spec = lambda_handler.spec_from_event(event, output=tmp_path / "rendered.png")

    assert spec.template == "asl-content-card"
    assert spec.output == tmp_path / "rendered.png"
    assert spec.format == "png"
    assert spec.data == {"title": "From data", "kind": "Article"}


def test_spec_from_event_supports_api_gateway_body(tmp_path: Path):
    event = {
        "body": """
        {
          "template": "ai-hero-certificate",
          "format": "pdf",
          "width": 1536,
          "height": 1024,
          "data": {"name": "Jane Doe"}
        }
        """
    }

    spec = lambda_handler.spec_from_event(event, output=tmp_path / "rendered.pdf")

    assert spec.template == "ai-hero-certificate"
    assert spec.format == "pdf"
    assert spec.width == 1536
    assert spec.height == 1024
    assert spec.data == {"name": "Jane Doe"}


def test_handler_returns_base64_response(monkeypatch, tmp_path: Path):
    rendered = tmp_path / "rendered.png"
    rendered.write_bytes(b"fake-png")

    def fake_spec_from_event(event, output=None):
        return lambda_handler.RenderSpec(
            template="asl-content-card",
            output=rendered,
            format="png",
        )

    def fake_render(spec):
        return spec.output

    monkeypatch.setattr(lambda_handler, "spec_from_event", fake_spec_from_event)
    monkeypatch.setattr(lambda_handler, "render", fake_render)

    response = lambda_handler.handler({"template": "asl-content-card"})

    assert response["statusCode"] == 200
    assert response["isBase64Encoded"] is True
    assert response["headers"]["Content-Type"] == "image/png"
    assert response["body"] == "ZmFrZS1wbmc="


def test_handler_rejects_missing_auth_token(monkeypatch):
    monkeypatch.setenv("BANNER_GENERATOR_AUTH_TOKEN", "secret-token")

    response = lambda_handler.handler({"template": "asl-content-card"})

    assert response["statusCode"] == 401
    assert "unauthorized" in response["body"]


def test_handler_accepts_bearer_auth_token(monkeypatch, tmp_path: Path):
    rendered = tmp_path / "rendered.png"
    rendered.write_bytes(b"fake-png")
    monkeypatch.setenv("BANNER_GENERATOR_AUTH_TOKEN", "secret-token")

    def fake_spec_from_event(event, output=None):
        return lambda_handler.RenderSpec(
            template="asl-content-card",
            output=rendered,
            format="png",
        )

    def fake_render(spec):
        return spec.output

    monkeypatch.setattr(lambda_handler, "spec_from_event", fake_spec_from_event)
    monkeypatch.setattr(lambda_handler, "render", fake_render)

    response = lambda_handler.handler(
        {
            "headers": {"authorization": "Bearer secret-token"},
            "body": {"template": "asl-content-card"},
        }
    )

    assert response["statusCode"] == 200
    assert response["body"] == "ZmFrZS1wbmc="


def test_handler_uploads_to_s3_when_target_is_present(monkeypatch, tmp_path: Path):
    rendered = tmp_path / "rendered.pdf"
    rendered.write_bytes(b"fake-pdf")
    upload_target = {
        "bucket": "certificates-bucket",
        "key": "certificates/example.pdf",
    }

    def fake_spec_from_event(event, output=None):
        return lambda_handler.RenderSpec(
            template="ai-hero-certificate",
            output=rendered,
            format="pdf",
        )

    def fake_render(spec):
        return spec.output

    def fake_upload_to_s3(path, target, content_type):
        assert path == rendered
        assert target == upload_target
        assert content_type == "application/pdf"
        return {"bucket": target["bucket"], "key": target["key"]}

    monkeypatch.setattr(lambda_handler, "spec_from_event", fake_spec_from_event)
    monkeypatch.setattr(lambda_handler, "render", fake_render)
    monkeypatch.setattr(lambda_handler, "_upload_to_s3", fake_upload_to_s3)

    response = lambda_handler.handler(
        {
            "template": "ai-hero-certificate",
            "format": "pdf",
            "s3": upload_target,
        }
    )

    assert response == {
        "ok": True,
        "format": "pdf",
        "content_type": "application/pdf",
        "s3": upload_target,
    }


def test_inline_html_is_rendered_with_the_secure_renderer(monkeypatch, tmp_path: Path):
    seen = {}

    def fake_render_document(html, job, output):
        seen.update(html=html, job=job, output=output)
        output.write_bytes(b"%PDF-fake")
        return output

    monkeypatch.setattr(lambda_handler, "render_document", fake_render_document)
    response = lambda_handler.handler(
        {
            "html": "<html><body>tree</body></html>",
            "format": "pdf",
            "width": 842,
            "height": 595,
            "pdf": {"page_format": "A4", "landscape": True, "scale": 1.33},
        }
    )

    assert response["statusCode"] == 200
    assert response["headers"]["Content-Type"] == "application/pdf"
    assert seen["html"] == "<html><body>tree</body></html>"
    assert seen["job"].pdf["landscape"] is True
    assert seen["job"].viewport == {"width": 842, "height": 595}
    assert not seen["output"].parent.exists()


def test_inline_html_rejects_unbounded_scale(monkeypatch):
    monkeypatch.setattr(lambda_handler, "render_document", lambda *a: None)
    response = lambda_handler.handler(
        {"html": "<p>x</p>", "format": "png", "width": 2000, "height": 1000,
         "image": {"device_scale_factor": 3}}
    )
    assert response["statusCode"] == 400
    assert "4096" in response["body"]


def _require_chromium():
    sync_api = pytest.importorskip("playwright.sync_api")
    manager = sync_api.sync_playwright().start()
    try:
        manager.chromium.launch().close()
    except Exception as exc:  # Chromium is not installed in every environment (e.g. CI)
        pytest.skip(f"Chromium unavailable: {exc}")
    finally:
        manager.stop()


def test_inline_html_renders_a_real_png_at_device_scale(tmp_path: Path):
    _require_chromium()
    output, format_name = lambda_handler.render_inline_html(
        {
            "html": "<html><body style='margin:0;background:#fdfaf3'>tree</body></html>",
            "format": "png",
            "width": 300,
            "height": 150,
            "image": {"device_scale_factor": 2},
        },
        output_dir=tmp_path,
    )
    data = output.read_bytes()
    assert format_name == "png"
    assert data.startswith(b"\x89PNG")
    assert int.from_bytes(data[16:20], "big") == 600


def test_certificate_without_an_instructor_is_a_400_not_a_default(monkeypatch):
    monkeypatch.delenv("BANNER_GENERATOR_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("BANNER_GENERATOR_TEMPLATE_BUCKET", raising=False)

    response = lambda_handler.handler(
        {
            "template": "dtc-cohort-certificate",
            "size": "zoomcamp-certificate",
            "format": "pdf",
            "data": {"name": "Ada Lovelace", "course_name": "ML Zoomcamp"},
        }
    )

    assert response["statusCode"] == 400
    assert "signature" in response["body"]
