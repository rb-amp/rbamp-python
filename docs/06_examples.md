# Examples

This chapter walks through 11 scenarios (10 in the table below plus Scenario 11) — from a minimal
"hello world" to a production deployment. Most scenarios have
parallel implementations in **MicroPython** (under
[`examples_upy/`](https://github.com/rb-amp/rbamp-python/tree/main/rbamp/examples_upy)) and **CPython** (under
[`examples_cpython/`](https://github.com/rb-amp/rbamp-python/tree/main/rbamp/examples_cpython)). The code below is a
**distillation of the key logic**, not a complete script; the full
versions live in the corresponding example files.

| # | Scenario | MicroPython | CPython |
|:---:|---|:---:|:---:|
| 1 | Quick read | [`01_quick_read.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/01_quick_read.py) | [`01_quick_read.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_cpython/01_quick_read.py) |
| 2 | Period meter + local display | [`02_oled_period.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/02_oled_period.py) | [`02_period_meter.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_cpython/02_period_meter.py) |
| 3 | Monitoring 3 modules on one bus | [`03_multi_module.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/03_multi_module.py) | [`03_multi_module_broadcast.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_cpython/03_multi_module_broadcast.py) |
| 4 | UI3 + MQTT per channel | [`04_mqtt.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/04_mqtt.py) | [`04_mqtt_publisher.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_cpython/04_mqtt_publisher.py) |
| 5 | Master-side bidirectional metering | [`07_bidirectional_energy.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/07_bidirectional_energy.py) | [`05_bidirectional_energy.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_cpython/05_bidirectional_energy.py) |
| 6 | Whole-home energy balance (multi-module + MQTT) | [`08_home_energy_balance.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/08_home_energy_balance.py) | [`07_home_energy_balance.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_cpython/07_home_energy_balance.py) |
| 7 | Event detection logging (EMA) | [`09_event_detection_logger.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/09_event_detection_logger.py) | no file |
| 8 | Local rotating logger | no file | [`08_rotating_file_logger.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_cpython/08_rotating_file_logger.py) |
| 9 | Battery-powered deep-sleep logger | [`06_deep_sleep.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/06_deep_sleep.py) | (not applicable) |
| 10 | Async streaming via `stream_period` | [`05_async_streaming.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/05_async_streaming.py) | no file (code in Scenario 10) |

> All scenarios assume that the sensor class and CT model are
> already configured via `dev.set_sensor_class()` + `dev.set_ct_model()`
> (see [05 · Quickstart](05_quickstart.md), Step 4). This is done
> once at install time — the settings are persisted to the module's
> flash and survive a reset.

---

## Scenario 1 — Quick read

**Goal:** print U / I / P / PF / frequency once per second. This is
the same "hello world" you wrote in
[05 · Quickstart](05_quickstart.md), but using `dev.read_all()`
— a single-shot read of the entire RT block into one
`RbAmpSnapshot` structure.

### CPython version

```python
import time
from smbus2 import SMBus
from rbamp import RbAmp, RbAmpError

with SMBus(1) as bus, RbAmp(bus, 0x50) as dev:
    while True:
        try:
            s = dev.read_all()
        except RbAmpError as e:
            print("read fail:", e)
            time.sleep(1)
            continue

        line = f"U={s.voltage:.1f} V  f={s.frequency} Hz   "
        for ch in range(s.channels):
            line += f"I{ch}={s.current[ch]:.2f}A  P{ch}={s.power[ch]:.1f}W  "
        print(line)
        time.sleep(1)
```

### MicroPython version

```python
import time
from machine import I2C, Pin
from rbamp import RbAmp, RbAmpError

i2c = I2C(0, scl=Pin(22), sda=Pin(21), freq=50_000)
with RbAmp(i2c, 0x50) as dev:
    while True:
        try:
            s = dev.read_all()
        except RbAmpError as e:
            print("read fail:", e)
            time.sleep(1)
            continue

        print("U={:.1f} V  f={} Hz".format(s.voltage, s.frequency))
        for ch in range(s.channels):
            print("  I{}={:.2f}A  P{}={:.1f}W".format(
                ch, s.current[ch], ch, s.power[ch]))
        time.sleep(1)
```

**What happens on the bus:** `dev.read_all()` on a UI3 performs ~53
byte transactions (13 float values × 4 bytes + 1 frequency byte).
At 50 kHz with retry headroom, that's on the order of 25-30 ms. If
you don't need every value, use the per-property accessors
(`dev.voltage`, `dev.read_current(ch)`).

---

## Scenario 2 — Period meter + local display

**Goal:** a Wh counter, updated once per minute, on a local
display. On MicroPython — an SSD1306 OLED on the same I²C bus. On
CPython — text output to stdout (you can attach a character LCD via
GPIO or use a web page — see Scenario 6).

### MicroPython version (SSD1306 OLED)

```python
import time
from machine import I2C, Pin
from ssd1306 import SSD1306_I2C
from rbamp import RbAmp, RbAmpStaleError, RbAmpSensorClass

i2c = I2C(0, scl=Pin(22), sda=Pin(21), freq=50_000)
oled = SSD1306_I2C(128, 64, i2c)   # OLED on the same bus, addr 0x3C

with RbAmp(i2c, 0x50) as dev:
    snapshots_ok = 0
    snapshots_bad = 0

    while True:
        time.sleep(60)
        try:
            snap = dev.read_period_snapshot()
            snapshots_ok += 1
        except RbAmpStaleError:
            snapshots_bad += 1
            continue

        oled.fill(0)
        oled.text("rbAmp Energy Meter", 0, 0)
        oled.text("{:.1f} W".format(snap.avg_p[0]), 0, 16, 1)
        oled.text("Wh: {:.4f}".format(dev.energy.wh(0)), 0, 32)
        oled.text("ok={} bad={}".format(snapshots_ok, snapshots_bad), 0, 48)
        oled.show()
```

### CPython version (period meter, no display)

```python
import time
from smbus2 import SMBus
from rbamp import RbAmp, RbAmpStaleError

with SMBus(1) as bus, RbAmp(bus, 0x50) as dev:
    snapshots_ok = 0
    snapshots_bad = 0

    while True:
        time.sleep(60)
        try:
            snap = dev.read_period_snapshot()
            snapshots_ok += 1
        except RbAmpStaleError:
            snapshots_bad += 1
            print("stale snapshot — skipping")
            continue

        print(f"P = {snap.avg_p[0]:.2f} W   "
              f"Wh = {dev.energy.wh(0):.4f}   "
              f"ok={snapshots_ok} bad={snapshots_bad}   "
              f"dt={snap.master_dt_ms} ms")
```

**Handling stale snapshots.** `dev.read_period_snapshot()` raises
`RbAmpStaleError` if the module hasn't managed to prepare a new
snapshot by read time. The package **keeps the previous timestamp**, so
the next successful snapshot covers the full interval and Wh stays
exact. A standard Python try/except
pattern.

---

## Scenario 3 — Monitoring 3 modules on one bus

**Goal:** poll 3 modules at addresses 0x50 / 0x51 / 0x52, snapshotted
**coherently** so their per-channel powers sum on the *same* mains
period.

> **Coherent snapshot:** one General-Call frame
> (`A5 27 <group> <tick_lo> <tick_hi>`) makes every module take its snapshot that opted
> in with `fleet.enable_gc_all()` — fleet skew < 10 µs, so the totals add
> up. `fleet.gc_latch()` sends the frame and returns the broadcast `tick`;
> `fleet.check_sync()` reads each module's witnessed tick back so you can
> flag one that missed the frame. (On v1.0/v1.1 firmware General-Call was
> unavailable and this scenario fell back to sequential per-device
> snapshots.) See
> [09 · API Reference](09_api_reference.md) for `RbAmpFleet`.

### CPython version

```python
import time
from smbus2 import SMBus
from rbamp import RbAmp, RbAmpFleet, RbAmpError, RbAmpStaleError

ADDRS = [0x50, 0x51, 0x52]
GC_GROUP = 0

with SMBus(1) as bus:
    fleet = RbAmpFleet(bus)
    for addr in ADDRS:
        try:
            dev = RbAmp(bus, addr); dev.begin()
        except RbAmpError as exc:
            print(f"skip 0x{addr:02X}: {exc}"); continue
        fleet.add(dev)

    # one-time: persist the General-Call snapshot opt-in on every module
    fleet.enable_gc_all(group=GC_GROUP)

    while True:
        time.sleep(60)

        tick = fleet.gc_latch(group=GC_GROUP)     # one all-call frame snapshots the bus
        time.sleep(0.050)                         # single shared settle
        sync = fleet.check_sync(expected_tick=tick)

        for dev, s in zip(fleet, sync):
            if not s.in_sync:                     # this module missed the frame
                print(f"  0x{s.addr:02X}  MISSED tick 0x{tick:04X}")
                continue
            try:
                snap = dev.read_period_snapshot(settle_ms=0, skip_latch=True)
            except RbAmpStaleError:
                continue
            print(f"  0x{dev.address:02X}  P={snap.avg_p[0]:.0f} W  "
                  f"Wh={dev.energy.wh(0):.3f}")
        print(f"  fleet ΣWh={fleet.total_energy_wh():.3f}  "
              f"in_sync={sum(s.in_sync for s in sync)}/{len(sync)}")
```

### MicroPython version

```python
import time
from machine import I2C, Pin
from rbamp import RbAmp, RbAmpFleet, RbAmpError, RbAmpStaleError

ADDRS = [0x50, 0x51, 0x52]
GC_GROUP = 0
i2c = I2C(0, scl=Pin(22), sda=Pin(21), freq=50_000)

fleet = RbAmpFleet(i2c)
for addr in ADDRS:
    try:
        dev = RbAmp(i2c, addr); dev.begin()
    except RbAmpError as exc:
        print("skip 0x{:02X}:".format(addr), exc); continue
    fleet.add(dev)

fleet.enable_gc_all(group=GC_GROUP)           # one-time, persisted

while True:
    time.sleep(60)

    tick = fleet.gc_latch(group=GC_GROUP)     # one all-call frame
    time.sleep_ms(50)                         # single shared settle
    sync = fleet.check_sync(expected_tick=tick)

    for dev, s in zip(fleet, sync):
        if not s.in_sync:
            print("  0x{:02X}  MISSED tick".format(s.addr))
            continue
        try:
            snap = dev.read_period_snapshot(settle_ms=0, skip_latch=True)
        except RbAmpStaleError:
            continue
        print("  0x{:02X}  P={:.0f} W  Wh={:.3f}".format(
            dev.address, snap.avg_p[0], dev.energy.wh(0)))
```

---

## Scenario 4 — UI3 + MQTT per channel

**Goal:** a UI3 module with 3 CT clamps on three independent lines.
Per-channel Wh counters, published to MQTT once per minute. Shows
that `dev.energy.wh(ch)` works on each channel independently — no
need for a manual `total_wh[3]` array on the master side.

### CPython (via `paho-mqtt`; install with `pip install paho-mqtt`)

```python
import time, json
from smbus2 import SMBus
import paho.mqtt.client as mqtt_client
from rbamp import RbAmp, RbAmpStaleError, RbAmpSensorClass

CH_NAMES = ["main", "heatpump", "lights"]

mqtt = mqtt_client.Client(mqtt_client.CallbackAPIVersion.VERSION2, "rbamp-ui3")
mqtt.connect("192.168.1.10", 1883, keepalive=60)
mqtt.loop_start()

with SMBus(1) as bus, RbAmp(bus, 0x50) as dev:
    while True:
        time.sleep(60)
        try:
            snap = dev.read_period_snapshot()
        except RbAmpStaleError:
            continue

        for ch in range(dev.channels):
            payload = json.dumps({
                "power":  round(snap.avg_p[ch], 1),
                "energy": round(dev.energy.wh(ch), 4),
            })
            mqtt.publish(f"rbamp/{CH_NAMES[ch]}/state",
                         payload, qos=1, retain=True)
```

### MicroPython (via `umqtt.simple`)

```python
import time, ujson
from machine import I2C, Pin
from umqtt.simple import MQTTClient
from rbamp import RbAmp, RbAmpStaleError, RbAmpSensorClass

CH_NAMES = [b"main", b"heatpump", b"lights"]

mqtt = MQTTClient(b"rbamp-ui3", b"192.168.1.10",
                  port=1883, keepalive=60)
mqtt.connect()

i2c = I2C(0, scl=Pin(22), sda=Pin(21), freq=50_000)
with RbAmp(i2c, 0x50) as dev:
    while True:
        time.sleep(60)
        try:
            snap = dev.read_period_snapshot()
        except RbAmpStaleError:
            continue

        for ch in range(dev.channels):
            payload = ujson.dumps({
                "power":  round(snap.avg_p[ch], 1),
                "energy": round(dev.energy.wh(ch), 4),
            })
            topic = b"rbamp/" + CH_NAMES[ch] + b"/state"
            mqtt.publish(topic, payload.encode(), qos=1, retain=True)
```

> On MicroPython, `umqtt.simple` is a synchronous, blocking client.
> For an async variant, use `mqtt_as` (an asyncio MQTT client) —
> see also Scenario 10.

For full HA auto-discovery on top of this pattern, see
[07 · DIY integrations](07_diy_integrations.md).

---

## Scenario 5 — Master-side bidirectional metering

**Goal:** split signed instantaneous power into gross-consume and
gross-export. Use this pattern on the BASIC module line, where the
**firmware** clips negative values in `snap.avg_p[ch]`
(period-averaged power) — sample `dev.read_power(0)` (instantaneous
power, **signed on all module lines**) at 10 Hz on the master side and bucket
the values yourself.

### CPython version

```python
import time
from smbus2 import SMBus
from rbamp import RbAmp, RbAmpIOError

with SMBus(1) as bus, RbAmp(bus, 0x50) as dev:
    consume_wh = 0.0
    export_wh  = 0.0
    t_prev = time.monotonic()
    last_print = t_prev

    while True:
        time.sleep(0.1)   # 10 Hz, matches the RT cadence

        t_now = time.monotonic()
        dt_s  = t_now - t_prev
        t_prev = t_now

        try:
            p = dev.read_power(0)
        except RbAmpIOError:
            continue

        dwh = p * dt_s / 3600.0
        if p >= 0:
            consume_wh += dwh
        else:
            export_wh  += -dwh

        # Print once per second
        if t_now - last_print >= 1.0:
            last_print = t_now
            print(f"P={p:.1f} W   "
                  f"cons={consume_wh:.4f} Wh  exp={export_wh:.4f} Wh  "
                  f"net={consume_wh - export_wh:.4f} Wh")
```

### MicroPython version

```python
import time
from machine import I2C, Pin
from rbamp import RbAmp, RbAmpIOError

i2c = I2C(0, scl=Pin(22), sda=Pin(21), freq=50_000)
with RbAmp(i2c, 0x50) as dev:
    consume_wh = 0.0
    export_wh  = 0.0
    t_prev = time.ticks_ms()

    while True:
        time.sleep_ms(100)

        t_now = time.ticks_ms()
        dt_s  = time.ticks_diff(t_now, t_prev) / 1000
        t_prev = t_now

        try:
            p = dev.read_power(0)
        except RbAmpIOError:
            continue

        dwh = p * dt_s / 3600.0
        if p >= 0:
            consume_wh += dwh
        else:
            export_wh  += -dwh
```

On a STANDARD (STD) module the period calls work unchanged and the
energy is net (export subtracts); the module's own import and export
counters are in `read_std_energy()` (Scenario 11). This master-side
split is only needed on BASIC modules for separate gross-consume /
gross-export reporting.

---

## Scenario 6 — Whole-home energy balance

**Goal:** 3 modules — mains (bidirectional), solar (generation
only), loads (UI3 for per-appliance). A combined dashboard is
published once per minute.

(Needs `pip install paho-mqtt`.)

```python
import time, json
from smbus2 import SMBus
import paho.mqtt.client as mqtt_client
from rbamp import (RbAmp, RbAmpFleet, RbAmpError,
                   RbAmpStaleError, RbAmpSensorClass)

GC_GROUP = 0

with SMBus(1) as bus:
    mains = RbAmp(bus, 0x50)   # bidirectional mains
    solar = RbAmp(bus, 0x51)   # generation only
    loads = RbAmp(bus, 0x52)   # UI3 — per-appliance
    devs = [mains, solar, loads]
    for d in devs:
        d.begin()

    fleet = RbAmpFleet(bus)
    for d in devs:
        fleet.add(d)
    fleet.enable_gc_all(group=GC_GROUP)   # one-time, persisted

    mqtt = mqtt_client.Client(mqtt_client.CallbackAPIVersion.VERSION2, "home-balance")
    mqtt.connect("192.168.1.10", 1883, keepalive=60)
    mqtt.loop_start()

    while True:
        time.sleep(60)

        # One coherent all-call snapshot for the whole bus (see Scenario 3)
        tick = fleet.gc_latch(group=GC_GROUP)
        time.sleep(0.050)                     # single shared settle
        sync = fleet.check_sync(expected_tick=tick)

        try:
            sm = mains.read_period_snapshot(settle_ms=0, skip_latch=True)
            ss = solar.read_period_snapshot(settle_ms=0, skip_latch=True)
            sl = loads.read_period_snapshot(settle_ms=0, skip_latch=True)
        except RbAmpStaleError:
            continue

        payload = {
            "mains":  round(mains.energy.wh(0), 3),
            "solar":  round(solar.energy.wh(0), 3),
            "hp":     round(loads.energy.wh(0), 3),
            "ac":     round(loads.energy.wh(1), 3),
            "ev":     round(loads.energy.wh(2), 3),
        }
        mqtt.publish("home/energy/balance",
                     json.dumps(payload), qos=1, retain=True)

        # let a dashboard alarm on a partial fleet (a module that missed the frame)
        in_sync = sum(s.in_sync for s in sync)
        mqtt.publish("home/energy/sync/in_sync",
                     f"{in_sync}/{len(sync)}", qos=1, retain=True)
```

On BASIC modules export is not counted by `energy.wh()`, so the `solar`
and `mains` figures above are consumption only. For an explicit gross-consume / gross-export split on mains, combine
this with the Scenario 5 pattern (a separate 10 Hz loop on
`mains.read_power(0)` in a background threading.Thread on CPython, or
`uasyncio.create_task` on MicroPython).

---

## Scenario 7 — Event detection logging (EMA)

**Goal:** on every 100 ms RT window, compare instantaneous power
with an exponential moving average. Log significant deviations —
loads like a microwave, kettle, or hairdryer "appear" in the log as
turn-on / turn-off events.

```python
import time
from smbus2 import SMBus
from rbamp import RbAmp, RbAmpIOError

EMA_ALPHA = 0.05
EVENT_THRESHOLD_W = 200.0

with SMBus(1) as bus, RbAmp(bus, 0x50) as dev:
    try:
        p_ema = dev.read_power(0)   # seed so the first read isn't an event
    except RbAmpIOError:
        p_ema = 0.0

    while True:
        time.sleep(0.1)
        try:
            p = dev.read_power(0)
        except RbAmpIOError:
            continue

        delta = p - p_ema
        p_ema = (1 - EMA_ALPHA) * p_ema + EMA_ALPHA * p

        if abs(delta) > EVENT_THRESHOLD_W:
            action = "TURN_ON" if delta > 0 else "TURN_OFF"
            print(f"{time.time():.0f}  {action}  delta={delta:.0f} W  "
                  f"P={p:.0f} W  EMA={p_ema:.0f}")
```

On MicroPython, apply the same substitutions: `time.sleep` →
`time.sleep_ms`, and `time.time()` → `time.time()` (available on
most ports) or `time.ticks_ms()`.

Combine this with the MQTT publishing from Scenario 4 for HA-side
automations.

---

## Scenario 8 — Local rotating logger (CPython)

**Goal:** write a period snapshot to a rotating CSV file once per
minute via the standard `logging.handlers.RotatingFileHandler`.
Useful for standalone deployments without WiFi / MQTT, or as a buffer
for deferred cloud sync.

```python
import time, logging
from logging.handlers import RotatingFileHandler
from smbus2 import SMBus
from rbamp import RbAmp, RbAmpStaleError

log = logging.getLogger("rbamp.csv")
log.setLevel(logging.INFO)
handler = RotatingFileHandler("rbamp.csv", maxBytes=1_000_000, backupCount=5)
handler.setFormatter(logging.Formatter("%(asctime)s,%(message)s",
                                       datefmt="%Y-%m-%dT%H:%M:%S"))
log.addHandler(handler)

with SMBus(1) as bus, RbAmp(bus, 0x50) as dev:
    while True:
        time.sleep(60)
        try:
            snap = dev.read_period_snapshot()
        except RbAmpStaleError:
            log.warning("stale")
            continue
        log.info(f"{snap.avg_p[0]:.1f},{dev.energy.wh(0):.4f},"
                 f"{snap.master_dt_ms}")
```

On MicroPython the standard `logging.handlers` module isn't
available — for a local log, use a simple `with open("log.csv", "a")`
plus manual rotation via `os.stat()` + `os.rename()`. See the full
example in `examples_upy/09_event_detection_logger.py`.

For deferred cloud sync (log locally, send once per hour), see the
"Hybrid: local storage + sync" section in
[08 · Cloud integrations](08_cloud_integrations.md).

---

## Scenario 9 — Battery-powered deep-sleep logger (MicroPython only)

**Goal:** an ESP32 (MicroPython) wakes once every 10 minutes,
takes a single period snapshot, publishes via WiFi+MQTT, and goes
back into deep sleep. Energy is persisted across sleep cycles via
RTC memory.

> ⚠ **Important note about deep-sleep and v1.0/v1.1 firmware.** On
> the current firmware, `dev.begin()` issues a CMD_LATCH_PERIOD
> primer that resets the firmware's period accumulator. This means
> that after a deep-sleep wake you cannot simply call
> `read_period_snapshot()` by default — that call would take another snapshot
> and return near-zero data covering only the ~50 ms since the
> primer. The correct pattern below uses `skip_latch=True` to read
> the data accumulated during the sleep interval, and the **known
> sleep duration** (`machine.deepsleep(SLEEP_MS)`) as dt —
> `time.ticks_ms()` after wake may be an unreliable source.

```python
import time, machine
from machine import I2C, Pin
from rbamp import RbAmp, RbAmpSensorClass

# Publishing stub. Replace with real WiFi+MQTT logic —
# see Scenario 4 (mqtt_publisher) for a template. In a deep-sleep
# scenario, the WiFi stack is brought up/torn down on every wake,
# which eats up the bulk of the energy budget.
def publish_via_wifi(power_w, total_wh, dt_s):
    print("P=%.1f W  Wh=%.4f  dt=%.1f s" % (power_w, total_wh, dt_s))

SLEEP_MS = 10 * 60 * 1000             # 10 minutes — fixed interval
RTC_MAGIC = b"\xCA\xFE\xFE\xED"

# RTC slow memory: persisted across deep-sleep wakes
rtc = machine.RTC()
state = rtc.memory()                  # bytes; empty on cold boot

def save_state(magic, wh_total, primer_done):
    # Simple layout: 4 bytes magic + 8 bytes float wh + 1 byte primer_done
    import struct
    rtc.memory(magic + struct.pack("dB", wh_total, 1 if primer_done else 0))

def load_state():
    import struct
    if len(state) < 4 + 8 + 1 or state[:4] != RTC_MAGIC:
        return False, 0.0, False
    wh_total, primer_done_byte = struct.unpack("dB", state[4:4+9])
    return True, wh_total, bool(primer_done_byte)

valid, rtc_total_wh, primer_done = load_state()
if not valid:
    rtc_total_wh = 0.0
    primer_done = False

i2c = I2C(0, scl=Pin(22), sda=Pin(21), freq=50_000)
with RbAmp(i2c, 0x50) as dev:    # __enter__ automatically calls begin() — the snapshot primer
    dev.energy.disable()         # the master owns Wh persistence itself

    if not primer_done:
        # First wake: the primer snapshot just discarded the "dirty" data.
        # Save the flag and go straight back to sleep — the next wake,
        # SLEEP_MS later, will get a full accumulator for the interval.
        save_state(RTC_MAGIC, rtc_total_wh, primer_done=True)
        machine.deepsleep(SLEEP_MS)

    # skip_latch=True reads what the begin() primer snapshot captured —
    # i.e. the accumulator for the elapsed sleep interval.
    snap = dev.read_period_snapshot(settle_ms=0, skip_latch=True)

    # Use the KNOWN sleep duration as dt
    dt_s = SLEEP_MS / 1000
    rtc_total_wh += snap.avg_p[0] * dt_s / 3600.0

    publish_via_wifi(snap.avg_p[0], rtc_total_wh, dt_s)  # stub

    save_state(RTC_MAGIC, rtc_total_wh, primer_done=True)

machine.deepsleep(SLEEP_MS)
```

The full sketch (with WiFi setup, MQTT publish, RTC magic-marker
guards) is in [`examples_upy/06_deep_sleep.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/06_deep_sleep.py).

**Energy budget** (ESP32-WROOM on a 2000 mAh Li-ion, 10-minute
interval):

- Active cycle: ~3 s (WiFi + MQTT + I²C) at ~80 mA → ~0.07 mAh per wake
- Sleep: ~10 µA (RTC + retained domains)
- ~10 mAh per day → 2000 mAh lasts ~6 months

CPython hosts (Raspberry Pi etc.) typically run on a 24/7 power
supply — deep sleep doesn't apply. For CPython battery operation,
see the section on power consumption and `systemd` suspend in
[08 · Cloud integrations](08_cloud_integrations.md).

---

## Scenario 10 — Async streaming via `stream_period` (Python-only feature)

**Goal:** integrate into an existing asyncio / uasyncio event loop.
The package provides an async generator `dev.stream_period(interval_s=...)`
that encapsulates the periodic snapshot plus automatic stale handling.

### CPython (via `asyncio` + `paho-mqtt-asyncio`, or flat)

```python
import asyncio
from smbus2 import SMBus
from rbamp import RbAmp, RbAmpSensorClass

async def main():
    with SMBus(1) as bus, RbAmp(bus, 0x50) as dev:
        # Once per minute, skip_stale=True (default) — stale snapshots are
        # automatically skipped without raising RbAmpStaleError
        async for snap in dev.stream_period(interval_s=60.0):
            print(f"P={snap.avg_p[0]:.2f} W,  Wh={dev.energy.wh(0):.4f}")

asyncio.run(main())
```

### MicroPython (via `uasyncio`)

```python
import uasyncio as asyncio
from machine import I2C, Pin
from rbamp import RbAmp, RbAmpSensorClass

async def reader(dev):
    async for snap in dev.stream_period(interval_s=60.0):
        print("P={:.2f} W,  Wh={:.4f}".format(snap.avg_p[0], dev.energy.wh(0)))

async def main():
    i2c = I2C(0, scl=Pin(22), sda=Pin(21), freq=50_000)
    with RbAmp(i2c, 0x50) as dev:
        # Run reader + other async tasks in parallel
        await asyncio.gather(
            reader(dev),
            # other_async_task(),
        )

asyncio.run(main())
```

`stream_period(interval_s=, skip_stale=)` parameters:

- `interval_s` — the period between snapshots (recommended ≥ 30 s)
- `skip_stale=True` (default) — stale snapshots are automatically
  skipped; the generator simply advances to the next interval
- `skip_stale=False` — stale snapshots are yielded with
  `snap.valid=False`, and the caller decides what to do with them

Full examples — [`examples_upy/05_async_streaming.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_upy/05_async_streaming.py)
(MicroPython) and the asyncio equivalent in the CPython examples.

---

## Scenario 11 — STD on-device energy (CPython)

**Goal:** on a STANDARD (STD) module, read the module's own life-time
energy counters and report what was used in each interval. There is no
separate example file for this scenario; the code below is complete.

> On-device energy is validated on CPython (`smbus2`). The MicroPython
> 16-bit path is implemented but not yet hardware-validated — prefer
> CPython for this scenario.

```python
import time
from smbus2 import SMBus
from rbamp import RbAmp, RbAmpNotSupportedError

with SMBus(1) as bus, RbAmp(bus, 0x50) as dev:
    if not dev.is_std:
        raise SystemExit("not an STD module")

    try:
        prev = dev.read_std_energy()
    except RbAmpNotSupportedError:
        raise SystemExit("this module does not provide on-device energy")

    while True:
        time.sleep(60)
        now = dev.read_std_energy()
        delta, restarted = RbAmp.std_energy_delta(prev, now)
        if delta is None:
            print("energy generation changed - readings not comparable")
        else:
            print("import %d Wh, export %d Wh, net %d Wh%s" % (
                delta.act_import_wh, delta.act_export_wh, delta.act_net_wh,
                " (module restarted)" if restarted else ""))
        prev = now
```

`std_energy_delta()` is safe across a power cut: a counter that comes back
slightly lower is treated as zero increase. Per-channel figures are in
`now.ch_import_uwh[ch]` / `ch_export_uwh[ch]` for `ch < now.channels`.

### The period calls on an STD module

The period calls from Scenario 2 work on an STD module as they do on
BASIC; the energy is net (export subtracts):

```python
import time
from smbus2 import SMBus
from rbamp import RbAmp, RbAmpStaleError

with SMBus(1) as bus, RbAmp(bus, 0x50) as dev:
    while True:
        time.sleep(60)
        try:
            snap = dev.read_period_snapshot()
        except RbAmpStaleError:
            continue    # nothing to report for this period; the next one covers it
        print("avg %.1f W, net %.4f Wh, total %.4f Wh%s" % (
            snap.avg_p_total, snap.wh_net, dev.energy.wh(0),
            " (module restarted)" if snap.module_restarted else ""))
```

`begin()` picks the period source from what the module reports: its energy
counters (the period is the difference of two readings; no latch command is
sent) or, on a module with latch banks only, latch bank 0. Latch banks are
also available directly — see "Latch banks" in
[09 · API Reference](09_api_reference.md).

---

## Scenario summary table

| # | LOC | Runtime | I²C bus | Period? | DRDY? | MQTT? | Persistence |
|:---:|:---:|---|:---:|:---:|:---:|:---:|---|
| 1 | ~25 | both | dedicated | no | no | no | no |
| 2 | ~35 | both (OLED on uPy) | shared with OLED (uPy) | yes | no | no | RAM |
| 3 | ~50 | both | shared, 3 modules | yes | no | no | RAM |
| 4 | ~50 | both | dedicated | yes | no | yes | retained MQTT |
| 5 | ~40 | both | dedicated | no (RT) | no | no | RAM (master-owned) |
| 6 | ~60 | both | shared, 3 modules | yes | no | yes | retained MQTT |
| 7 | ~40 | both | dedicated | no (RT) | no | no | RAM |
| 8 | ~30 | CPython | dedicated | yes | no | no | rotating-log file |
| 9 | ~50 | MicroPython only | dedicated | yes | no | yes | RTC memory + MQTT |
| 10 | ~25 | both (asyncio/uasyncio) | dedicated | yes | no | (optional) | RAM |
| 11 | ~20 | CPython (STD module) | dedicated | no (on-device) | no | no | module life-time counters |

## Production deployment (CPython only)

For a long-running 24/7 deployment on a Linux SBC, a **systemd
service** is recommended. The full example is in
[`examples_cpython/10_systemd_service.py`](https://github.com/rb-amp/rbamp-python/blob/main/rbamp/examples_cpython/10_systemd_service.py)
(it includes an `--install` helper that generates the
`/etc/systemd/system/rbamp.service` unit file).

Basic structure:

```python
#!/usr/bin/env python3
# /usr/local/bin/rbamp_daemon.py  (make it executable: sudo chmod +x /usr/local/bin/rbamp_daemon.py)
import sys, signal, time, logging
from smbus2 import SMBus
from rbamp import RbAmp, RbAmpSensorClass

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("rbamp")

shutdown = False
def on_signal(sig, frame):
    global shutdown
    log.info("Received signal %d, shutting down gracefully", sig)
    shutdown = True

signal.signal(signal.SIGTERM, on_signal)
signal.signal(signal.SIGINT,  on_signal)

with SMBus(1) as bus, RbAmp(bus, 0x50) as dev:
    log.info("rbAmp daemon started")
    while not shutdown:
        try:
            snap = dev.read_period_snapshot()
            log.info("P=%.1f W, Wh=%.4f", snap.avg_p[0], dev.energy.wh(0))
        except Exception as e:
            log.warning("snapshot failed: %s", e)
        time.sleep(60)

log.info("rbAmp daemon stopped")
```

And the unit itself:

```ini
# /etc/systemd/system/rbamp.service
[Unit]
Description=rbAmp I2C AC sensor daemon
After=network.target

[Service]
Type=simple
ExecStart=/usr/local/bin/rbamp_daemon.py
Restart=on-failure
RestartSec=5
# the user must be in the i2c group: sudo usermod -aG i2c pi
User=pi

[Install]
WantedBy=multi-user.target
```

To start: `sudo systemctl enable --now rbamp`. Logs: `journalctl -u rbamp -f`.

## What's next

- [07 · DIY integrations](07_diy_integrations.md) — Home Assistant /
  Node-RED / OpenHAB built on these scenarios
- [08 · Cloud integrations](08_cloud_integrations.md) — AWS IoT /
  Azure / GCP / InfluxDB Cloud / generic webhook
- [09 · API Reference](09_api_reference.md) — every public class +
  method + property + exception
- [10 · Troubleshooting](10_troubleshooting.md) — when scenarios
  misbehave on your bench


---

[← Quickstart](05_quickstart.md) | [Contents](01_overview.md) | [DIY Integrations →](07_diy_integrations.md)

---

*Source & issues: [`rb-amp/rbamp-python`](https://github.com/rb-amp/rbamp-python) · this page in the repo: [`docs/06_examples.md`](https://github.com/rb-amp/rbamp-python/blob/main/docs/06_examples.md)*
