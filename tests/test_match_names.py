from app.match_names import format_fixture_name, split_fixture_teams


def test_format_fixture_adds_space_after_vs_separator():
    assert format_fixture_name("Melbourne Renegades V/SBrisbane Heat") == "Melbourne Renegades vs Brisbane Heat"


def test_format_fixture_normalizes_existing_spacing():
    assert format_fixture_name("Melbourne Renegades   vs   Brisbane Heat") == "Melbourne Renegades vs Brisbane Heat"


def test_format_fixture_preserves_non_fixture_text():
    assert format_fixture_name("Unknown fixture") == "Unknown fixture"
