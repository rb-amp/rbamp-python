"""User-allowed writes must work on a shipped module (REG_MODE == 0) and the
library must never consult REG_MODE. The only refusal for CT configuration is
the factory-paired lock, which the library reports from the read-back."""
from __future__ import annotations

import pytest

from rbamp import _registers_v2 as R
from rbamp import (RbAmp, RbAmpModeError, RbAmpSensorClass)


class _ReadLog:
    """Wraps the mock and records every register read."""

    def __init__(self, inner):
        self._inner = inner
        self.reads = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def read_byte(self, addr, reg):
        self.reads.append(reg)
        return self._inner.read_byte(addr, reg)


@pytest.fixture
def prod(mock_backend):
    assert mock_backend._regs[R.REG_MODE] == 0     # a shipped module
    return _ReadLog(mock_backend)


def test_all_user_writes_succeed_with_reg_mode_zero(prod):
    dev = RbAmp(prod, addr=0x50)
    dev.begin()
    dev.set_sensor_class(RbAmpSensorClass.SCT_013)
    dev.set_ct_model(3)
    dev.set_ct_model_ch(1, 3)
    dev.set_label("panel-1")
    dev.enable_gc(True)
    dev.set_group_id(4)
    dev.prepare_address_change(0x51)
    dev.commit_address_change()
    assert dev.address == 0x51
    assert dev.read_sensor_class() == 1


def test_library_never_reads_reg_mode(prod):
    dev = RbAmp(prod, addr=0x50)
    dev.begin()
    dev.set_sensor_class(RbAmpSensorClass.SCT_013)
    dev.set_ct_model_ch(0, 3)
    dev.set_label("x")
    dev.set_group_id(2)
    dev.prepare_address_change(0x52)
    dev.commit_address_change()
    assert R.REG_MODE not in prod.reads


def test_paired_module_still_refuses_via_readback(mock_backend):
    """Negative control: a factory-paired module (class 2, a bound channel)
    keeps refusing a forced write."""
    mock_backend._regs[R.REG_SENSOR_CLASS] = 2
    mock_backend._channel_models[0] = 1
    dev = RbAmp(mock_backend, addr=0x50)
    dev.begin()
    with pytest.raises(RbAmpModeError):
        dev.set_sensor_class(RbAmpSensorClass.SCT_013)


def test_cli_address_text_has_no_mode_requirement(capsys):
    from rbamp import _cli
    src = open(_cli.__file__).read()
    assert "REG_MODE" not in src
    assert "factory-provisioning" not in src
