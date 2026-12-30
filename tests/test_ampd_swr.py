"""Test av swr_from_powers i spe_ampd: SWR uträknat ur uteffekt och reflekterad effekt."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spe_ampd import swr_from_powers


def test_ingen_reflektion_ger_ett():
    assert swr_from_powers(300.0, 0.0) == 1.0


def test_jonnys_exempel():
    # 294 W ut och 21 W reflekterat (2026-12-30): ungefär 1,7
    assert swr_from_powers(294.0, 21.0) == 1.73


def test_for_lag_effekt_ger_inget():
    assert swr_from_powers(10.0, 1.0) is None


def test_reflekterat_lika_med_eller_over_ut_ger_inget():
    assert swr_from_powers(100.0, 100.0) is None
    assert swr_from_powers(100.0, 120.0) is None


def test_saknade_varden_ger_inget():
    assert swr_from_powers(None, 5.0) is None
    assert swr_from_powers(300.0, None) is None
    assert swr_from_powers(300.0, -1.0) is None
