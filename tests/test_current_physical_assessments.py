from robot.services.current_physical_assessments import (
    MAX_COMPARISONS,
    build_current_assessments,
)


def row(location, source, value, *, quantity="temperature_c", unit="c", status="available", fresh=True):
    return {"location": {"id": location, "name": location.title()} if location else None,
            "provider": {"id": "mqtt"}, "source_id": f"mqtt/{source}", "quantity": quantity,
            "value": value, "unit": unit, "status": status, "fresh": fresh,
            "received_at": "2026-01-01T00:00:00+00:00", "age_seconds": 1,
            "observed_at": None, "source_time_reliable": False, "clock_trust": "unknown",
            "provenance": ["mqtt"]}


def locations(*ids):
    return [{"id": name, "name": name.title()} for name in ids]


def test_grouping_preserves_individual_sources_and_comparison_is_calculation():
    results = build_current_assessments([row("study", "one", 22), row("living", "two", 25),
                                         row("study", "humidity", 43, quantity="humidity_percent", unit="%rh")],
                                        locations("study", "living"))
    group = next(item for item in results if item["type"] == "location_environmental_evidence" and item["location"]["id"] == "study")
    assert len(group["evidence"]) == 2
    assert {item["quantity"] for item in group["evidence"]} == {"temperature_c", "humidity_percent"}
    comparison = next(item for item in results if item["type"] == "location_temperature_comparison")
    assert comparison["result"] == {"relation": "warmer", "difference": 3, "quantity": "temperature_c", "unit": "c"}
    assert len(comparison["evidence"]) == 2


def test_invalid_stale_unassigned_and_hidden_evidence_cannot_produce_a_comparison():
    results = build_current_assessments([row("a", "stale", 30, fresh=False), row("b", "bad-unit", 21, unit="f"),
                                         row(None, "unassigned", 20), row("private", "hidden", 22)], locations("a", "b"))
    assert all(item["type"] != "location_temperature_comparison" for item in results)
    assert {item["location"]["id"] for item in results} == {"a", "b"}
    assert all(item["reason"] == "no_eligible_observations" for item in results)


def test_multiple_temperatures_are_ambiguous_and_never_averaged():
    results = build_current_assessments([row("a", "first", 20), row("a", "second", 21),
                                         row("b", "other", 24)], locations("a", "b"))
    assert all(item["type"] != "location_temperature_comparison" for item in results)
    assert len(results[0]["evidence"]) == 2


def test_exact_equality_and_bounded_comparison_count():
    ids = [f"room{i:02}" for i in range(20)]
    results = build_current_assessments([row(name, name, 20) for name in ids], locations(*ids))
    comparisons = [item for item in results if item["type"] == "location_temperature_comparison"]
    assert len(comparisons) == MAX_COMPARISONS
    assert comparisons[0]["result"]["relation"] == "equal"
