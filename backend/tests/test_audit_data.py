"""Regression tests for data-handling defects found in the independent audit (see AUDIT_REPORT.md)."""

import pytest
from conftest import upload


def analyze(client, project, content, **body):
    dataset = upload(client, project["id"], content).json()
    response = client.post(f"/api/datasets/{dataset['id']}/analyses", json=body)
    assert response.status_code == 201, response.text
    return dataset, response.json()


def chart(client, dataset, **params):
    return client.get(f"/api/datasets/{dataset['id']}/chart", params=params)


def test_sodium_and_none_control_group_are_not_missing_values(client, project):
    dataset = upload(client, project["id"], "element,treatment,v\nNa,None,1\nK,dose,2\n").json()
    rows = client.get(f"/api/datasets/{dataset['id']}/preview").json()["rows"]
    assert rows[0] == {"element": "Na", "treatment": "None", "v": 1.0}
    assert all(c["missing"] == 0 for c in dataset["meta"]["columns"])


@pytest.mark.parametrize("token", ["", "NA", "N/A", "n/a", "NaN", "nan", "null", "NULL", "#N/A"])
def test_documented_missing_tokens(client, project, token):
    dataset = upload(client, project["id"], f"a,b\n1,{token}\n2,5\n").json()
    column = dataset["meta"]["columns"][1]
    assert (column["missing"], column["type"]) == (1, "numeric")


def test_empty_spreadsheet_rows_are_not_counted(client, project):
    dataset, result = analyze(client, project, "a,b\n1,2\n3,4\n,\n,\n,\n")
    assert dataset["meta"]["row_count"] == 2
    assert result["results"]["quality"]["duplicate_rows"] == 0
    assert "Skipped 3 completely empty row(s)" in dataset["meta"]["warnings"][0]


def test_quoted_delimiter_in_header(client, project):
    response = upload(client, project["id"], '"mass, g";volume\n1;2\n')
    assert response.status_code == 201, response.text
    assert [c["name"] for c in response.json()["meta"]["columns"]] == ["mass, g", "volume"]


def test_decimal_comma_is_explained(client, project):
    meta = upload(client, project["id"], "t;v\n1;2,5\n2;3,5\n").json()["meta"]
    assert "Decimal commas" in meta["warnings"][0]


@pytest.mark.parametrize(
    "header, expected",
    [
        ("caffeine_mg,reaction_time_ms", ("caffeine_mg", "reaction_time_ms")),
        ("response,time_s", ("time_s", "response")),
        ("length_m,lifetime_h", ("length_m", "lifetime_h")),
    ],
)
def test_automatic_axes_do_not_reverse_measurements(client, project, header, expected):
    content = header + "\n" + "".join(f"{i},{i * 2 + 1}\n" for i in range(1, 12))
    trend = analyze(client, project, content)[1]["results"]["trend"]
    assert (trend["x"], trend["y"]) == expected
    assert trend["auto_axes"] is True


def test_identifier_columns_are_not_default_axes_and_guess_is_disclosed(client, project):
    content = "trial,length_m,period_s\n" + "".join(f"{i},{i / 5},{i / 3}\n" for i in range(1, 12))
    trend = analyze(client, project, content)[1]["results"]["trend"]
    assert (trend["x"], trend["y"]) == ("length_m", "period_s")
    assert "chosen automatically" in trend["notes"][0]
    chosen = analyze(client, project, content, x="trial", y="period_s")[1]["results"]["trend"]
    assert chosen["auto_axes"] is False
    assert not any("automatically" in n for n in chosen["notes"])


def test_weak_and_tiny_trends_carry_warnings(client, project):
    noise = "x,y\n1,5\n2,9\n3,4\n4,8\n5,6\n6,5\n7,8\n8,6\n"
    trend = analyze(client, project, noise)[1]["results"]["trend"]
    notes = " ".join(trend["notes"])
    assert trend["weak_fit"] is True
    assert "explains little" in notes and "not a quality standard" in notes
    assert "Only 8 complete pairs" in notes


def test_rounding_noise_is_not_a_direction_or_spread(client, project):
    symmetric = "x,y\n" + "".join(f"{i / 10 + 0.1},{(i / 10 - 0.55) ** 2}\n" for i in range(12))
    assert analyze(client, project, symmetric)[1]["results"]["trend"]["reading"]["described"] is False
    result = analyze(client, project, "x,y\n" + "".join(f"{i},0.1\n" for i in range(7)))[1]
    assert (result["statistics"]["y"]["std"], result["statistics"]["y"]["mean"]) == (0, 0.1)
    assert result["results"]["trend"]["r_squared"] is None
    assert result["results"]["trend"]["reading"]["sample_direction"] == "unchanged"


def test_unfittable_magnitudes_are_reported_not_half_filled(client, project):
    dataset, result = analyze(client, project, "x,y\n1,1e308\n2,-1e308\n3,1e308\n4,5\n")
    assert result["results"]["trend"]["available"] is False
    assert "Rescale" in result["results"]["trend"]["reason"]
    response = chart(client, dataset, type="histogram", x="y")
    assert response.status_code == 422, response.text


def test_millisecond_timestamps_keep_their_precision(client, project):
    content = "t_ms,v\n" + "".join(f"{1795000000000 + i * 100},{i}\n" for i in range(5))
    dataset, result = analyze(client, project, content)
    assert result["statistics"]["t_ms"]["max"] - result["statistics"]["t_ms"]["min"] == 400
    points = chart(client, dataset, type="line", x="t_ms", y="v").json()["points"]
    assert [p["x"] for p in points] == [1795000000000 + i * 100 for i in range(5)]


def test_near_perfect_correlation_is_not_rounded_to_one(client, project):
    content = "x,y\n" + "".join(f"{i},{i + (0.001 if i == 5 else 0)}\n" for i in range(11))
    pair = analyze(client, project, content)[1]["results"]["correlation"]["pairs"][0]
    assert 0.999999 < pair["pearson"] < 1


def test_bar_categories_stay_distinct(client, project):
    dataset = upload(client, project["id"], "g,v\n1000001,1\n1000002,2\n").json()
    points = chart(client, dataset, type="bar", x="g", y="v").json()["points"]
    assert [p["x"] for p in points] == ["1000001", "1000002"]


def test_report_figure_table_does_not_round_observed_values(client, project):
    analyze(client, project, "time_s,pressure_kpa\n" + "".join(f"{i},{101 + i}.3251\n" for i in range(6)))
    report = client.post(f"/api/projects/{project['id']}/reports").json()
    figure = next(s for s in report["content"]["sections"] if s["key"] == "visualization")
    assert "| 0 | 101.3251 |" in figure["content"]
