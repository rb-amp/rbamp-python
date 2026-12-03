# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.6.2] — 2026-12-03

Two corrections: a repeated period window is no longer booked twice, and the wording around user configuration no longer suggests a factory mode.

### Fixed
- BASIC `read_period_snapshot()` no longer books the same window twice when a latch is acknowledged but not executed. In that case the module keeps the previous window with the valid flag set, so the read looked fresh. A read whose (`latch_ms`, commit count) pair is bitwise equal to the last consumed snapshot, with no module restart in between (uptime not lower; an unknown uptime counts as no restart), now raises `RbAmpStaleError`: nothing is integrated, the energy anchor is not advanced and the remembered pair is not updated. A restarted module is never flagged, and `begin()` clears the memory. After this error retry WITH a latch; skipping the latch is valid only right after a not-valid result of your own latch. The STD path is unchanged.
- User configuration is not mode-gated. The library never consults the module's mode byte, and every user write (sensor class, CT model single and per channel, label, group, fleet configuration, saving the user configuration, the two-phase address change) works on a shipped module. Only a factory-paired module refuses a class or model change, and the library reports that from the module's read-back. The `rbamp address` command no longer says the module must be in a provisioning mode, the `RbAmpModeError` description names what it covers (sensor class not set yet, or a factory-paired module whose configuration is locked), and the forced-write lock message no longer says the force path "works in factory mode only".

## [1.6.1] — 2026-11-01

Period metering now works on STD modules with the same calls as on BASIC, the latch-bank calls are added, and BASIC-only calls are refused cleanly on STD modules.

### Added
- Period metering on STD modules (`read_period_snapshot`, `read_period_avg_power` / `read_period_avg_p`, `read_period_max_power`, `is_period_valid`, `latch_period`, `dev.energy`). The source is decided once at `begin()`: a module with on-device counters uses the difference of two counter readings on the master's schedule (no latch command is sent); a module with latch banks only latches bank 0 (latch-to-latch, at least 300 ms settle); a module with neither raises `RbAmpNotSupportedError`. A counter generation change, or a bank that lost its arm after a module reset, is re-anchored and that period is skipped (`RbAmpStaleError`). The period snapshot gains `avg_p_total`, `wh_net` and `module_restarted`. A counter-based period has no peak power, and a per-channel average only on a single-channel module.
- Latch-bank calls, available whenever the module reports banks: `dev.std_arm_banks(mask)`, `dev.std_latch(bank)`, `dev.std_read_latch(bank)` (an `RbAmpStdLatch`: P/Q/S, peaks, energy in mW·samples, per-channel energy and average power) and `RbAmp.std_latch_wh(snap, dt_ms, ch)`. A bank's valid flag is sticky, not a freshness flag: read a bank at least 300 ms after latching it.
- Sensor models 11 (50 A) and 13 (100 A) of the clamp class are characterized, with rated / full-scale / peak limits. Model 12 (80 A) is unchanged.

### Fixed
- Calls that exist only on the BASIC register map (sensor-class / CT-model configuration, reset and address change, identity registers, error / event channel, fleet and General-Call helpers, `read_period_latch_ms`, `wait_ready`) now raise `RbAmpNotSupportedError` on an STD module instead of reading or writing the wrong address.
- `set_ct_model_ch_force()` on a factory-paired module reports `RbAmpModeError` ("factory-paired module: configuration locked") when the firmware refuses the write. The force path works in factory mode only.

## [1.6.0] — 2026-10-22

> Public releases resume with this version; intermediate versions (1.4.x, 1.5.x) were released internally only.

Adds the STD module line (16-bit register map) alongside the existing modules, per-channel period energy on 5/7-channel modules, and an SCT-013 rating-switch correction. One `RbAmp` class serves both module lines; the module type is detected automatically at `begin()`.

### Added
- SCT-013-060 and -100 are accepted (they were refused client-side as reserved); sensor-model clip limits updated to measured values.
- STD module line (16-bit map), auto-detected. Common readers (`voltage`, `current`, `power`, `power_factor`, `frequency`) work on every module; STD-only calls raise `RbAmpNotSupportedError` on a module that does not provide them.
  - On-device energy: `dev.read_std_energy()` (active import/export/net + reactive, Wh/mWh/µWh, per-channel); `RbAmp.std_energy_delta(prev, now)` (power-cut-safe).
  - Multi-phase: `dev.read_voltage_angle(phase)`, `dev.read_phase_sequence()`, `dev.read_reactive(ch)`, `dev.read_apparent(ch)`.
  - Starting current: `dev.get_start_current()` / `dev.set_start_current(µA)` + `dev.save_config()`.
  - `dev.read_std_voltage/channel/totals/config/health()`, `dev.set_time()`, `dev.is_std`; value objects `RbAmpStdEnergy/Voltage/Channel/Config/Health`; `RbAmpNotSupportedError`.
  - Validated on CPython (`smbus2`); the MicroPython 16-bit path is implemented but not yet hardware-validated.
- Per-channel period energy on 5/7-channel modules: `dev.read_period_avg_power(ch)` resolves every channel; the period snapshot and the Wh accumulator cover all channels.
- SCT-013 rating-switch correction: when a channel is switched to a different sensor model, current/power/energy are corrected to the selected model relative to the gain the module applies; power factor and voltage unchanged. Automatic; `dev.set_rating_correction()`, `dev.ct_rating_scale(ch)`, `dev.ct_rating_status(ch)`. Firmware that performs this itself is detected and left alone.
- Read-before-write guard on sensor-class / CT-model writes; `dev.set_ct_model_ch_force()`, `dev.read_sensor_class()`.

### Fixed
- Period snapshot on 5/7-channel modules no longer errored on channels beyond the third.

## [1.5.0] — 2026-09-04

Per-channel CT-model assignment for all channels, senior-SKU support (UI5/UI7),
sensor-model registry, and persist fix. Firmware: v1.4.18+.

### Added
- **UI5 / UI7 support (senior SKUs)**: auto-detected via `REG_TOPOLOGY` +
  `REG_HW_VARIANT`; `dev.channels` returns 5 or 7; all live/period readers
  work uniformly for `ch 0..channels-1`.
- **Per-channel CT model, any channel**: `dev.set_ct_model_ch(channel, code)` and
  `dev.read_ct_model_ch(channel)` now accept `channel 0..channels-1`. Channels
  0-2 use the flat register path; channels 3+ use the channel-access window
  (field 15).
- **Registry-driven model validation**: the model registry is now the
  single source for CT model codes. Auto-generated into `rbamp/_sensor_models.py`;
  the old hand-maintained `_CT_ACCEPTED` dict is gone.
- `RbAmpWindowField.CT_MODEL = 15` (public enum).
- `RbAmpFleet.aligned_snapshot()` populates per-channel lists for the module's
  full channel width.

### Fixed
- **CT model / sensor class now persist in production.** Prior versions persisted
  these via `CMD_SAVE_GAINS`, which is factory-gated — on a production module the
  save was a silent no-op, so the binding applied to RAM but was lost on reboot.
  Now persists via `CMD_SAVE_USER_CONFIG` (ungated). **Users of prior versions in
  production silently lost the CT model binding on every reboot — update before
  shipping devices.**

## [1.4.0] — 2026-08-19

Senior-SKU support (UI5/UI7), senior-channel RT metrics, fleet-aligned
snapshots for multi-channel modules.

## [1.3.1] — 2026-07-30
### Changed
- Refreshed the multi-module examples (`examples_cpython/03_multi_module_broadcast.py`,
  `examples_upy/03_multi_module.py`) and the whole-home energy-balance examples
  (`examples_cpython/07_home_energy_balance.py`, `examples_upy/08_home_energy_balance.py`)
  to the v1.3 coherent General-Call latch (`CAP_GC_LATCH`): `RbAmpFleet.enable_gc_all()`
  → `gc_latch()` → `check_sync()`, replacing the pre-v1.3 sequential per-device latching.
  The whole-home example now also publishes a `home/energy/sync/in_sync` MQTT topic.
  Examples-only patch — library API unchanged.

