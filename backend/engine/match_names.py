"""Consistent fixture parsing and normalization for ProTrader247 names."""
import re

_SEPARATOR = re.compile(r"\s+(?:v\s*/\s*s|vs?\.?)\s*", re.IGNORECASE)


def normalize_team(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").casefold())


def split_fixture_teams(value: str):
    """Split fixture text even when there is no space after V/S (e.g. V/SZimbabwe)."""
    parts = _SEPARATOR.split((value or "").strip(), maxsplit=1)
    return [part.strip() for part in parts] if len(parts) == 2 else []


def format_fixture_name(value: str) -> str:
    """Return a readable fixture label with spaces around the V/S separator."""
    parts = split_fixture_teams(value)
    if len(parts) == 2 and all(parts):
        return f"{parts[0]} vs {parts[1]}"
    return re.sub(r"\\s+", " ", (value or "")).strip()


def fixture_tokens(value: str):
    return [normalize_team(part) for part in split_fixture_teams(value) if normalize_team(part)]


def row_matches_fixture(row_text: str, fixture: str) -> bool:
    tokens = fixture_tokens(fixture)
    row = normalize_team(row_text)
    return len(tokens) == 2 and all(token in row for token in tokens)
