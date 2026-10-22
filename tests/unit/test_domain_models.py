from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from datasheet_agent.domain import (
    BoundingBox,
    Document,
    ParameterKind,
    ParameterValue,
)


def test_document_accepts_valid_sha256() -> None:
    now = datetime.now(timezone.utc)
    document = Document(
        document_id="doc-1",
        sha256="a" * 64,
        source_name="manual.pdf",
        source_path=Path("manual.pdf"),
        source_type="application/pdf",
        created_at=now,
        updated_at=now,
    )

    assert document.document_id == "doc-1"


def test_bbox_must_fit_inside_page() -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x0=0, y0=0, x1=101, y1=20, page_width=100, page_height=100)


def test_derived_parameter_requires_formula() -> None:
    with pytest.raises(ValidationError):
        ParameterValue(name="power", value="39.6", unit="mW", kind=ParameterKind.DERIVED)


@pytest.mark.parametrize(
    "code", [None, "002010300023", "123", "１２３４５６７８９０１２", 2010300023]
)
def test_document_component_code_validation(code):
    now = datetime.now(timezone.utc)
    fields = dict(
        document_id="doc-1",
        sha256="a" * 64,
        source_name="manual.pdf",
        source_path=Path("manual.pdf"),
        source_type="application/pdf",
        created_at=now,
        updated_at=now,
        component_code=code,
    )
    if code is None or code == "002010300023":
        assert Document(**fields).component_code == code
    else:
        with pytest.raises(ValidationError):
            Document(**fields)
