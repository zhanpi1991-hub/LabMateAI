import pytest
from conftest import upload

# x: 1..8 ; y = 2x + 1 exactly, except one large value in z
CSV = "x,y,z,label\n1,3,10,a\n2,5,11,b\n3,7,12,a\n4,9,11,b\n5,11,10,a\n6,13,12,b\n7,15,11,a\n8,17,100,b\n"


def analyse(client, project, content, **body):
    dataset = upload(client, project["id"], content)
    assert dataset.status_code == 201, dataset.text
    response = client.post(f"/api/datasets/{dataset.json()['id']}/analyses", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_valid_upload_detects_columns(client, project):
    meta = upload(client, project["id"], CSV).json()["meta"]
    assert meta["row_count"] == 8
    assert {c["name"]: c["type"] for c in meta["columns"]} == {
        "x": "numeric", "y": "numeric", "z": "numeric", "label": "text",
    }


@pytest.mark.parametrize(
    "content, fragment",
    [
        ("", "empty"),
        ("a,b\n", "no data rows"),
        ("a,a\n1,2\n", "Duplicate column"),
        ("a,\n1,2\n", "blank column name"),
        ("a,b\n1,2,3\n", "Line 2 has 3 fields"),
        ("a,b\n1\n", "Line 2 has 1 fields"),
        ('a,b\n1,"unterminated\n', "Malformed CSV"),
        ("1,2\n3,4\n", "looks like data"),
    ],
)
def test_invalid_csv_rejected(client, project, settings, content, fragment):
    response = upload(client, project["id"], content)
    assert response.status_code == 422, response.text
    assert fragment in response.json()["error"]["message"]
    assert not settings.upload_dir.exists() or not list(settings.upload_dir.iterdir())


def test_binary_wrong_extension_and_wrong_mime_rejected(client, project):
    assert upload(client, project["id"], b"\x89PNG\x00\x00", "image.csv").status_code == 422
    assert upload(client, project["id"], "a\n1\n", "data.exe").status_code == 415
    assert upload(client, project["id"], "a\n1\n", "data.csv", "image/png").status_code == 415


def test_size_and_shape_limits(client, project):
    big = "a,b\n" + "1,2\n" * 60_000  # about 240 KB, above the 0.2 MB test limit
    assert upload(client, project["id"], big).status_code == 413
    assert "Too many rows" in upload(client, project["id"], "a\n" + "1\n" * 1001).text
    wide = ",".join(f"c{i}" for i in range(21)) + "\n" + ",".join("1" * 21) + "\n"
    assert "Too many columns" in upload(client, project["id"], wide).text


def test_path_in_filename_is_never_used(client, project, settings):
    dataset = upload(client, project["id"], "a,b\n1,2\n", "..\\..\\evil/../x.csv").json()
    assert dataset["filename"] == "x.csv"
    stored = list(settings.upload_dir.iterdir())
    assert len(stored) == 1 and stored[0].name != "x.csv"


def test_semicolon_bom_and_windows_encoding(client, project):
    assert upload(client, project["id"], "﻿t;v\n1;2\n".encode("utf-8")).json()["meta"]["column_count"] == 2
    meta = upload(client, project["id"], "temp °C,v\n1,2\n".encode("cp1252")).json()["meta"]
    assert meta["columns"][0]["name"] == "temp °C"
    assert any("Windows-1252" in w for w in meta["warnings"])


def test_mixed_column_is_not_silently_coerced(client, project):
    meta = upload(client, project["id"], "v\n1\n2\nthree\n4\n").json()["meta"]
    assert meta["columns"][0]["type"] == "text"
    assert "non-numeric" in meta["warnings"][0]


def test_preview_returns_actual_rows(client, project):
    dataset = upload(client, project["id"], "x,y\n1,\n2,5\n").json()
    body = client.get(f"/api/datasets/{dataset['id']}/preview").json()
    assert body["rows"] == [{"x": 1.0, "y": None}, {"x": 2.0, "y": 5.0}]
    assert body["total"] == 2


def test_descriptive_statistics_match_hand_calculation(client, project):
    # values 2,4,4,4,5,5,7,9: mean 5, median 4.5, sample SD sqrt(32/7)
    result = analyse(client, project, "v\n2\n4\n4\n4\n5\n5\n7\n9\n")
    s = result["statistics"]["v"]
    assert s["count"] == 8
    assert s["mean"] == 5
    assert s["median"] == 4.5
    assert s["std"] == pytest.approx((32 / 7) ** 0.5)
    assert (s["min"], s["max"], s["q1"], s["q3"]) == (2, 9, 4, 5.5)


def test_trend_correlation_and_outlier(client, project):
    result = analyse(client, project, CSV, x="x", y="y")
    trend = result["results"]["trend"]
    assert trend["slope"] == pytest.approx(2)
    assert trend["intercept"] == pytest.approx(1)
    assert trend["r_squared"] == pytest.approx(1)
    assert trend["reading"]["sample_direction"] == "upward" and "direction" not in trend
    pair = result["results"]["correlation"]["pairs"][0]
    assert (pair["a"], pair["b"], pair["pearson"], pair["spearman"]) == ("x", "y", 1, 1)
    outliers = result["results"]["outliers"]
    assert outliers["z"]["points"] == [{"row": 8, "value": 100}]
    assert outliers["x"]["points"] == []
    # flagged values are kept
    assert result["statistics"]["z"]["max"] == 100


def test_curved_data_is_flagged(client, project):
    content = "x,y\n" + "".join(f"{i},{i * i}\n" for i in range(12))
    assert any("non-linear" in n for n in analyse(client, project, content)["results"]["trend"]["notes"])


def test_missing_values(client, project):
    result = analyse(client, project, "a,b\n1,10\n,20\n3,NA\n5,40\n")
    assert result["statistics"]["a"] == result["statistics"]["a"] | {"count": 3, "missing": 1, "mean": 3}
    assert result["results"]["quality"]["missing_by_column"] == {"a": 1, "b": 1}
    assert result["results"]["trend"]["n"] == 2
    assert result["results"]["trend"]["available"] is False


def test_duplicate_rows(client, project):
    result = analyse(client, project, "a,b\n1,2\n1,2\n3,4\n1,2\n")
    assert result["results"]["quality"]["duplicate_rows"] == 2
    assert result["results"]["quality"]["duplicate_row_numbers"] == [2, 4]
    assert result["statistics"]["a"]["count"] == 4


def test_degenerate_columns_do_not_crash(client, project):
    result = analyse(client, project, "a,b\n5,1\n5,2\n5,3\n5,4\n")
    assert result["statistics"]["a"]["std"] == 0
    assert result["results"]["outliers"]["a"]["evaluated"] is False
    assert result["results"]["correlation"]["pairs"][0]["pearson"] is None
    single = analyse(client, project, "a\n1\n")
    assert single["statistics"]["a"]["std"] is None
    assert single["results"]["trend"] is None


def test_analysis_errors(client, project):
    dataset = upload(client, project["id"], "name\nbob\n").json()
    response = client.post(f"/api/datasets/{dataset['id']}/analyses", json={})
    assert response.json()["error"]["code"] == "no_numeric_columns"
    dataset = upload(client, project["id"], CSV).json()
    for body in ({"columns": ["label"]}, {"x": "x"}, {"x": "x", "y": "x"}, {"x": "nope", "y": "y"}):
        assert client.post(f"/api/datasets/{dataset['id']}/analyses", json=body).status_code == 422
    assert client.post("/api/datasets/999/analyses", json={}).status_code == 404


def test_charts_use_uploaded_values(client, project):
    dataset = upload(client, project["id"], CSV).json()
    url = f"/api/datasets/{dataset['id']}/chart"
    line = client.get(url, params={"type": "line", "x": "x", "y": "y"}).json()
    assert line["points"][:2] == [{"x": 1, "y": 3}, {"x": 2, "y": 5}]
    assert line["is_sample"] is False
    assert len(client.get(url, params={"type": "scatter", "x": "x", "y": "z"}).json()["points"]) == 8
    bar = client.get(url, params={"type": "bar", "x": "label", "y": "y"}).json()
    assert bar["points"] == [{"x": "a", "y": 9, "n": 4}, {"x": "b", "y": 11, "n": 4}]
    assert "MEAN" in bar["notes"][0]
    histogram = client.get(url, params={"type": "histogram", "x": "z", "bins": 5}).json()
    assert sum(p["y"] for p in histogram["points"]) == 8
    assert client.get(url, params={"type": "line", "x": "label", "y": "y"}).status_code == 422
    assert client.get(url, params={"type": "pie", "x": "x"}).status_code == 422


def test_column_descriptions(client, project):
    dataset = upload(client, project["id"], CSV).json()
    url = f"/api/datasets/{dataset['id']}/columns"
    body = client.patch(url, json={"descriptions": {"x": "trial number"}}).json()
    assert body["meta"]["columns"][0]["description"] == "trial number"
    assert client.patch(url, json={"descriptions": {"q": "?"}}).status_code == 422


def test_delete_dataset(client, project, settings):
    dataset = upload(client, project["id"], CSV).json()
    assert client.delete(f"/api/datasets/{dataset['id']}").status_code == 204
    assert client.get(f"/api/projects/{project['id']}/datasets").json() == []
    assert list(settings.upload_dir.iterdir()) == []
