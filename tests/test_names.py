from lichtkaart.naming import format_name


def test_street_and_place():
    doc = {"straatnaam": "Kootwijkerduinweg", "woonplaatsnaam": "Kootwijk", "weergavenaam": "x"}
    assert format_name(doc) == "Kootwijkerduinweg, Kootwijk"


def test_falls_back_to_municipality():
    doc = {"straatnaam": "Houtvesterijweg", "gemeentenaam": "Apeldoorn"}
    assert format_name(doc) == "Houtvesterijweg, Apeldoorn"


def test_only_display_name():
    assert format_name({"weergavenaam": "Hoog Soeren"}) == "Hoog Soeren"


def test_nothing():
    assert format_name(None) is None
    assert format_name({}) is None
