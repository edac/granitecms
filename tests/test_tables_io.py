import pytest

from granitecms.models import DataTable
from granitecms.services import tables_io as io


def col(kind, **extra):
    return {"key": "c", "label": "C", "type": kind, "required": False, "options": [], **extra}


def test_coerce_types():
    assert io.coerce(col("number"), "1,200") == 1200
    assert io.coerce(col("number"), "3.5") == 3.5
    assert io.coerce(col("boolean"), "Yes") is True
    assert io.coerce(col("boolean"), "") is False
    assert io.coerce(col("date"), "2024-02-29") == "2024-02-29"
    assert io.coerce(col("text"), "  hi ") == "hi"
    assert io.coerce(col("text"), "") is None
    assert io.coerce(col("select", options=["a", "b"]), "a") == "a"


@pytest.mark.parametrize("kind,value,extra", [
    ("number", "abc", {}), ("boolean", "maybe", {}), ("date", "2024-02-30", {}),
    ("email", "nope", {}), ("select", "z", {"options": ["a"]}), ("text", "", {"required": True}),
])
def test_coerce_rejects(kind, value, extra):
    with pytest.raises(ValueError):
        io.coerce(col(kind, **extra), value)


def test_parse_csv_and_infer():
    headers, records = io.parse_upload("x.csv", "Name;Age;Start;Site\nAnn;31;2020-01-02;https://a.b\nBo;7;2021-05-06;https://c.d\n".encode())
    assert headers == ["Name", "Age", "Start", "Site"] and len(records) == 2
    columns = io.infer_columns(headers, records)
    assert [c["type"] for c in columns] == ["text", "number", "date", "url"]
    assert [c["key"] for c in columns] == ["name", "age", "start", "site"]


def test_parse_json_variants_and_errors():
    headers, records = io.parse_upload("x.json", b'[{"a": 1, "b": true}, {"a": 2, "c": "x"}]')
    assert headers == ["a", "b", "c"] and records[1]["b"] is None
    _, records = io.parse_upload("x.json", b'{"rows": [{"a": 1}]}')
    assert records == [{"a": 1}]
    with pytest.raises(io.ImportError_):
        io.parse_upload("x.json", b"[1, 2]")
    with pytest.raises(io.ImportError_):
        io.parse_upload("x.csv", b"")


def test_normalise_columns_makes_unique_safe_keys():
    columns = io.normalise_columns([{"label": "First Name"}, {"label": "First name"}, {"label": "2nd"}])
    assert [c["key"] for c in columns] == ["first_name", "first_name_2", "f_2nd"]


def test_export_round_trip(app):
    table = DataTable.query.filter_by(slug="team").one()
    headers, records = io.parse_upload("team.csv", io.export_csv(table).encode())
    assert headers == table.column_keys
    assert [r["name"] for r in records] == ["Avery Stone", "Jordan Reyes", "Sam Okafor"]
    headers, records = io.parse_upload("team.json", io.export_json(table).encode())
    assert records[0]["email"] == "avery@example.com"


def test_gallery_values():
    from granitecms.services.tables_io import coerce
    column = {"key": "images", "label": "Images", "type": "gallery"}
    assert coerce(column, ["a.jpg", " b.jpg ", ""]) == ["a.jpg", "b.jpg"]
    assert coerce(column, "a.jpg, b.jpg|c.jpg\nd.jpg") == ["a.jpg", "b.jpg", "c.jpg", "d.jpg"]  # a CSV cell
    assert coerce(column, '["a.jpg", "b.jpg"]') == ["a.jpg", "b.jpg"]
    assert coerce(column, []) is None and coerce(column, "") is None
    try:
        coerce(dict(column, required=True), [])
    except ValueError as exc:
        assert "required" in str(exc)
    else:
        raise AssertionError("an empty required gallery was accepted")


def test_formatted_text_values():
    from granitecms.services.tables_io import coerce
    column = {"key": "description", "label": "Description", "type": "richtext"}
    assert coerce(column, "<h2>Brief</h2><p>We built it.</p>") == "<h2>Brief</h2><p>We built it.</p>"
    # plain text (a CSV cell, or a former Long text value) becomes paragraphs, safely
    assert coerce(column, "First line\n\nA < B & C") == "<p>First line</p><p>A &lt; B &amp; C</p>"
    assert coerce(column, "<p></p>") is None and coerce(column, "<p><br></p>") is None
    assert coerce(column, '<p><img src="/media/a.png"></p>') == '<p><img src="/media/a.png"></p>'
