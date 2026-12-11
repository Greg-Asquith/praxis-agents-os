# apps/api/tests/services/artifacts/test_render_document.py

"""Rendered CSV artifact page tests."""

from services.artifacts.render_document import render_artifact_document


def test_csv_page_escapes_cells_and_keeps_quoted_commas() -> None:
    page = render_artifact_document(
        artifact_type="csv",
        title="<b>Q4</b>",
        content=b'name,note\r\n"Smith, J","<script>alert(1)</script>"\r\n',
    ).decode()

    assert "<title>&lt;b&gt;Q4&lt;/b&gt;</title>" in page
    assert "<th>name</th><th>note</th>" in page
    assert "<td>Smith, J</td><td>&lt;script&gt;alert(1)&lt;/script&gt;</td>" in page
    assert "<script" not in page
