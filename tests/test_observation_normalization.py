import pytest

from robot.physical import normalize_measurement


@pytest.mark.parametrize("quantity,value,unit,expected", [
    ("temperature_c", 68, "f", (20, "c")),
    ("pressure_hpa", 101000, "pa", (1010, "hpa")),
    ("distance_m", 200, "cm", (2, "m")),
    ("co2_ppm", 400, "ppm", (400, "ppm")),
    ("eco2_ppm", 400, "ppm", (400, "ppm")),
])
def test_supported_units(quantity, value, unit, expected):
    assert normalize_measurement(quantity, value, unit) == expected


@pytest.mark.parametrize("quantity,value,unit", [
    ("temperature_c", True, "c"), ("temperature_c", float("nan"), "c"),
    ("humidity_percent", 101, "%rh"), ("co2_ppm", 400, "ppb"),
    ("unrecognized", 1, "c"),
])
def test_invalid_measurements_rejected(quantity, value, unit):
    with pytest.raises(ValueError):
        normalize_measurement(quantity, value, unit)
