"""BASIC period snapshot: a lost latch returns the previous window with
valid=1; a repeated (latch_ms, commit_cnt) pair is treated as stale."""
from __future__ import annotations

import pytest

from rbamp import _registers_v2 as R
from rbamp import RbAmp, RbAmpStaleError


def _dev(mock_backend):
    dev = RbAmp(mock_backend, addr=0x50)
    dev.begin()
    return dev


def test_two_identical_snapshots_second_is_stale(mock_backend):
    dev = _dev(mock_backend)
    mock_backend.advance_ms(60_000)
    snap = dev.read_period_snapshot()
    assert snap.valid
    wh = dev.energy.wh(0)
    anchor = dev._last_latch_ms

    mock_backend.advance_ms(60_000)
    mock_backend.lose_latch = True          # ACKed, not executed
    with pytest.raises(RbAmpStaleError):
        dev.read_period_snapshot()

    assert dev.energy.wh(0) == wh           # nothing integrated
    assert dev._last_latch_ms == anchor     # anchor not advanced


def test_skip_latch_repeat_is_stale(mock_backend):
    dev = _dev(mock_backend)
    mock_backend.advance_ms(60_000)
    dev.read_period_snapshot()
    mock_backend.advance_ms(60_000)
    with pytest.raises(RbAmpStaleError):
        dev.read_period_snapshot(skip_latch=True)


def test_retry_with_latch_integrates_full_interval(mock_backend):
    dev = _dev(mock_backend)
    mock_backend.advance_ms(60_000)
    dev.read_period_snapshot()
    mock_backend.advance_ms(60_000)
    mock_backend.lose_latch = True
    with pytest.raises(RbAmpStaleError):
        dev.read_period_snapshot()
    mock_backend.lose_latch = False
    mock_backend.advance_ms(60_000)
    snap = dev.read_period_snapshot()
    assert snap.valid
    assert snap.master_dt_ms >= 120_000     # covers both periods


def test_remembered_pair_not_updated_by_stale(mock_backend):
    dev = _dev(mock_backend)
    mock_backend.advance_ms(60_000)
    dev.read_period_snapshot()
    prev = dev._basic_prev
    mock_backend.lose_latch = True
    for _ in range(2):
        mock_backend.advance_ms(60_000)
        with pytest.raises(RbAmpStaleError):
            dev.read_period_snapshot()
    assert dev._basic_prev == prev


def test_restart_is_never_flagged(mock_backend):
    dev = _dev(mock_backend)
    mock_backend._set_u32_le(R.REG_UPTIME_S, 5000)
    mock_backend.advance_ms(60_000)
    dev.read_period_snapshot()
    # module restarted: uptime dropped, window counters happen to repeat
    mock_backend._set_u32_le(R.REG_UPTIME_S, 3)
    mock_backend.lose_latch = True
    mock_backend.advance_ms(60_000)
    snap = dev.read_period_snapshot()
    assert snap.valid


def test_unknown_uptime_counts_as_no_restart(mock_backend):
    dev = _dev(mock_backend)
    mock_backend._set_u32_le(R.REG_UPTIME_S, 5000)
    mock_backend.advance_ms(60_000)
    dev.read_period_snapshot()
    mock_backend._set_u32_le(R.REG_UPTIME_S, 0)
    mock_backend.lose_latch = True
    mock_backend.advance_ms(60_000)
    with pytest.raises(RbAmpStaleError):
        dev.read_period_snapshot()


def test_begin_clears_memory(mock_backend):
    dev = _dev(mock_backend)
    mock_backend.advance_ms(60_000)
    dev.read_period_snapshot()
    assert dev._basic_prev is not None
    mock_backend.lose_latch = True
    dev.begin()
    assert dev._basic_prev is None
    mock_backend.advance_ms(60_000)
    assert dev.read_period_snapshot().valid  # first read after begin is never flagged
