"""Period API on STD modules (v1.6.1): same calls as BASIC, three sources.

* on-device counters (CAPS bit 13)  -> difference of two counter readings, no latch
* latch banks only (bit 8, no 13)   -> latch-to-latch on bank 0
* neither                            -> RbAmpNotSupportedError
Plus the bank calls (std_arm_banks / std_latch / std_read_latch / std_latch_wh),
available whenever bit 8 is set.
"""

import pytest

from rbamp import (
    RbAmp, RbAmpNotSupportedError, RbAmpParamError, RbAmpStaleError,
)
from rbamp import _std_registers as S
from rbamp import _std as std
from rbamp.tests.conftest import MockBackend
from rbamp.tests.test_std import _three_phase, _dev, CAPS_FULL

CAPS_COUNTERS = CAPS_FULL & ~S.CAP_MULTI_LATCH | S.CAP_ONDEVICE_ENERGY
CAPS_UI1_7E = CAPS_FULL | S.CAP_MULTI_LATCH | S.CAP_ONDEVICE_ENERGY      # bits 8 + 13
CAPS_BANKS_ONLY = (CAPS_FULL & ~S.CAP_ONDEVICE_ENERGY & ~S.CAP_ENERGY_UWH) | S.CAP_MULTI_LATCH
CAPS_NEITHER = CAPS_FULL & ~S.CAP_ONDEVICE_ENERGY & ~S.CAP_MULTI_LATCH

HOUR_MS = 3_600_000


def _set_bank0(m, nsamp=1000, win=5, p_mw=2_000_000, che=(1_000_000, 2_000_000, 3_000_000)):
    """Bank 0 snapshot: totals + per-channel import energy in mW·samples."""
    b = S.LATCH(0)
    m.set_u8(S.REG_PD_VALID, 0x01)
    m.set_i32(b + S.LATCH_P, p_mw)
    m.set_i32(b + S.LATCH_Q, 100_000)
    m.set_i32(b + S.LATCH_S, 2_100_000)
    m.set_i64(b + S.LATCH_E_POS, sum(che))
    m.set_i64(b + S.LATCH_E_NEG, 0)
    m.set_u32(b + S.LATCH_NSAMP, nsamp)
    m.set_u32(b + S.LATCH_WIN_CNT, win)
    m.set_i32(b + S.LATCH_MAX_P, 5_000_000)
    m.set_i32(b + S.LATCH_MAX_I, 20_000_000)
    for c, e in enumerate(che):
        m.set_i64(b + S.LATCH_CHE(c) + S.LATCH_CHE_E_POS, e)
        m.set_i64(b + S.LATCH_CHE(c) + S.LATCH_CHE_E_NEG, 0)


def _cmds(m):
    return [d[0] for r, d in m.writes if r == S.REG_COMMAND]


# ---------------------------------------------------------------------------
# Source selection
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("caps,src", [
    (CAPS_COUNTERS, std.PERIOD_COUNTERS),
    (CAPS_UI1_7E, std.PERIOD_COUNTERS),          # bits 8+13 -> counters win
    (CAPS_BANKS_ONLY, std.PERIOD_LATCH),
    (CAPS_NEITHER, std.PERIOD_NONE),
])
def test_period_source(caps, src):
    assert std.period_source(caps) == src
    assert _dev(_three_phase(caps=caps)).std.period_source == src


# ---------------------------------------------------------------------------
# Counters (also image 0x7E: bits 8 + 13)
# ---------------------------------------------------------------------------

def _bump_energy(m, net_uwh, ch_uwh):
    base = S.ENERGY_BASE
    imp = m.mem and int.from_bytes(bytes(m.mem[base + S.ENERGY_E_ACT_IMP_UWH + i] for i in range(8)),
                                   "little", signed=True)
    m.set_i64(base + S.ENERGY_E_ACT_IMP_UWH, imp + net_uwh)
    net = int.from_bytes(bytes(m.mem[base + S.ENERGY_E_ACT_NET_UWH + i] for i in range(8)),
                         "little", signed=True)
    m.set_i64(base + S.ENERGY_E_ACT_NET_UWH, net + net_uwh)
    for c, d in enumerate(ch_uwh):
        a = S.GROUP_ENERGY_UWH(c) + S.GROUP_ENERGY_UWH_E_IMP
        v = int.from_bytes(bytes(m.mem[a + i] for i in range(8)), "little", signed=True)
        m.set_i64(a, v + d)


@pytest.mark.parametrize("caps", [CAPS_COUNTERS, CAPS_UI1_7E])
def test_counters_period_snapshot_no_latch_command(caps):
    m = _three_phase(caps=caps)
    d = _dev(m)
    m.writes.clear()
    m._now += HOUR_MS
    _bump_energy(m, 3_000_000, (1_000_000, 1_000_000, 1_000_000))   # 3 Wh over 1 h
    snap = d.read_period_snapshot()
    assert snap.valid
    assert snap.master_dt_ms == HOUR_MS
    assert snap.wh_net == pytest.approx(3.0)
    assert snap.avg_p_total == pytest.approx(3.0)       # 3 Wh / 1 h = 3 W
    assert snap.avg_p[:3] == pytest.approx([1.0, 1.0, 1.0])
    assert d.energy.wh(0) == pytest.approx(1.0)
    assert d.energy.wh(2) == pytest.approx(1.0)
    assert S.CMD_LATCH_PERIOD not in _cmds(m)           # no latch command sent
    assert d.is_period_valid() is True                  # anchored
    d.latch_period()                                    # no-op on counters
    assert S.CMD_LATCH_PERIOD not in _cmds(m)


def test_counters_second_period_is_independent():
    m = _three_phase(caps=CAPS_COUNTERS)
    d = _dev(m)
    m._now += HOUR_MS
    _bump_energy(m, 2_000_000, (0, 0, 0))
    d.read_period_snapshot()
    m._now += HOUR_MS
    _bump_energy(m, 4_000_000, (0, 0, 0))
    snap = d.read_period_snapshot()
    assert snap.wh_net == pytest.approx(4.0)             # only the new difference


def test_counters_max_power_and_multichannel_avg_unsupported():
    d = _dev(_three_phase(caps=CAPS_COUNTERS))
    with pytest.raises(RbAmpNotSupportedError):
        d.read_period_max_power()
    with pytest.raises(RbAmpNotSupportedError):
        d.read_period_avg_power(0)            # >1 channel: totals only


def test_counters_generation_change_reanchors():
    m = _three_phase(caps=CAPS_COUNTERS)
    d = _dev(m)
    m.set_u32(S.REG_LT_GEN, 99)
    m._now += HOUR_MS
    with pytest.raises(RbAmpStaleError):
        d.read_period_snapshot()
    m._now += HOUR_MS
    _bump_energy(m, 1_000_000, (0, 0, 0))
    assert d.read_period_snapshot().wh_net == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# Latch banks only (bit 8, no bit 13)
# ---------------------------------------------------------------------------

def test_bank_only_primes_and_snapshots_bank0():
    m = _three_phase(caps=CAPS_BANKS_ONLY)
    _set_bank0(m)
    d = _dev(m)
    assert m.mem[S.REG_PERIOD_ARM] & 0x01               # armed at begin
    assert _cmds(m).count(S.CMD_LATCH_PERIOD) == 1      # primer latch
    m.writes.clear()
    t0 = m._now
    m._now += HOUR_MS - 300
    snap = d.read_period_snapshot()
    assert (S.REG_LATCH_BANK, bytes([0])) in m.writes   # target first ...
    assert _cmds(m) == [S.CMD_LATCH_PERIOD]             # ... then the opcode
    assert m._now - t0 >= HOUR_MS                       # settled >= 300 ms
    assert snap.valid
    assert snap.avg_p_total == pytest.approx(2000.0)
    assert snap.avg_p[:3] == pytest.approx([1.0, 2.0, 3.0])   # E_ch / NSAMP, mW -> W
    assert snap.max_p == pytest.approx(5000.0)
    assert d.read_period_max_power() == pytest.approx(5000.0)
    assert d.read_period_avg_power(1) == pytest.approx(2.0)
    assert d.is_period_valid() is True
    # energy accumulator integrates avg_p x master dt
    assert d.energy.wh(1) == pytest.approx(2.0 * snap.master_dt_ms / 3.6e6)


def test_bank_only_empty_snapshot_disarmed_rearms():
    m = _three_phase(caps=CAPS_BANKS_ONLY)
    _set_bank0(m, win=0)
    d = _dev(m)
    m.set_u8(S.REG_PERIOD_ARM, 0)                       # module reset lost the arm mask
    m.writes.clear()
    with pytest.raises(RbAmpStaleError):
        d.read_period_snapshot()
    assert m.mem[S.REG_PERIOD_ARM] & 0x01               # re-armed
    assert _cmds(m).count(S.CMD_LATCH_PERIOD) == 2      # the latch + a new primer


def test_bank_never_latched_is_stale():
    m = _three_phase(caps=CAPS_BANKS_ONLY)
    d = _dev(m)
    m.set_u8(S.REG_PD_VALID, 0)
    with pytest.raises(RbAmpStaleError):
        d.read_period_snapshot()
    assert d.is_period_valid() is False


# ---------------------------------------------------------------------------
# Neither source
# ---------------------------------------------------------------------------

def test_neither_source_refuses_period_calls():
    d = _dev(_three_phase(caps=CAPS_NEITHER))
    for call in (lambda: d.read_period_snapshot(), lambda: d.latch_period(),
                 lambda: d.is_period_valid(), lambda: d.read_period_avg_power(0),
                 lambda: d.read_period_max_power()):
        with pytest.raises(RbAmpNotSupportedError):
            call()


# ---------------------------------------------------------------------------
# Bank API
# ---------------------------------------------------------------------------

def test_bank_calls_available_with_bit8_whatever_the_source():
    m = _three_phase(caps=CAPS_UI1_7E)                  # counters source, bit 8 set
    _set_bank0(m)
    d = _dev(m)
    m.writes.clear()
    d.std_arm_banks(0x03)
    assert m.mem[S.REG_PERIOD_ARM] == 0x03
    d.std_latch(1)
    assert (S.REG_LATCH_BANK, bytes([1])) in m.writes
    assert _cmds(m) == [S.CMD_LATCH_PERIOD]
    snap = d.std_read_latch(0)
    assert snap.bank == 0 and snap.win_count == 5 and snap.nsamp == 1000
    assert snap.p_avg == pytest.approx(2000.0)
    assert snap.max_i == pytest.approx(20.0)
    assert snap.p_avg_ch[:3] == pytest.approx([1.0, 2.0, 3.0])


def test_bank_calls_refused_without_bit8_or_on_basic_or_bad_bank():
    d = _dev(_three_phase(caps=CAPS_COUNTERS))
    for call in (lambda: d.std_arm_banks(1), lambda: d.std_latch(0),
                 lambda: d.std_read_latch(0)):
        with pytest.raises(RbAmpNotSupportedError):
            call()
    b = RbAmp(MockBackend(channels=3), addr=0x50)
    b.begin()
    with pytest.raises(RbAmpNotSupportedError):
        b.std_arm_banks(1)
    u = _dev(_three_phase(caps=CAPS_UI1_7E))
    with pytest.raises(RbAmpParamError):
        u.std_latch(8)
    with pytest.raises(RbAmpParamError):
        u.std_read_latch(-1)


def test_std_read_latch_disarmed_empty_bank_rearms_and_raises():
    m = _three_phase(caps=CAPS_UI1_7E)
    _set_bank0(m, win=0)
    d = _dev(m)
    m.set_u8(S.REG_PERIOD_ARM, 0)
    m.writes.clear()
    with pytest.raises(RbAmpStaleError):
        d.std_read_latch(0)
    assert m.mem[S.REG_PERIOD_ARM] & 0x01
    assert _cmds(m) == [S.CMD_LATCH_PERIOD]


def test_std_latch_wh():
    m = _three_phase(caps=CAPS_UI1_7E)
    _set_bank0(m, nsamp=1000)
    snap = _dev(m).std_read_latch(0)
    wh_in, wh_out = RbAmp.std_latch_wh(snap, HOUR_MS)
    # E_pos 6e6 mW·samples, 1000 samples over 1 h -> 6e6/1000 mW avg-ish: 6 Wh
    assert wh_in == pytest.approx(6_000_000 / 1000.0 / 1000 * 1.0)
    assert wh_out == 0.0
    w1, _ = RbAmp.std_latch_wh(snap, HOUR_MS, 1)
    assert w1 == pytest.approx(2_000_000 / 1000.0 / 1000 * 1.0)
    with pytest.raises(RbAmpParamError):
        RbAmp.std_latch_wh(snap, HOUR_MS, 7)
    snap.nsamp = 0
    with pytest.raises(RbAmpStaleError):
        RbAmp.std_latch_wh(snap, HOUR_MS)
