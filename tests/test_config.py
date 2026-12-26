from src.config import LEAGUES, SEASONS


def test_season_range_is_16_seasons():
    assert len(SEASONS) == 16
    assert SEASONS[0] == 2010 and SEASONS[-1] == 2025


def test_two_leagues():
    assert LEAGUES == ["bl1", "bl2"]
