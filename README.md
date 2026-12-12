# Colosseum Equipment

[![CI](https://github.com/tps01/colosseum-equipment/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/tps01/colosseum-equipment/actions/workflows/ci.yml?query=branch%3Adevelop)

## Documentation

- [Getting started](https://tps01.github.io/colosseum-equipment/guides/getting_started.html)
- [Equipment API](https://tps01.github.io/colosseum-equipment/api/equipment.html) and [I/O API](https://tps01.github.io/colosseum-equipment/api/io.html)
- [Config reference](https://tps01.github.io/colosseum-equipment/config_reference.html)
- [Raw serial](https://tps01.github.io/colosseum-equipment/api/serial.html) and [SCPI](https://tps01.github.io/colosseum-equipment/api/scpi.html)

API reference (GitHub Pages): <https://tps01.github.io/colosseum-equipment/>

Framework hub: <https://tps01.github.io/colosseum-core/>

First-party Colosseum plugin providing `col.equipment.*` and `col.io.*`
(instruments, transports, DIO, I2C, SPI). Use `driver = "sim"` for offline
smoke; live rows use VISA or a native transport.

## Install

Download the wheel from [GitHub Releases](https://github.com/tps01/colosseum-equipment/releases)
and install it in the same environment as core. Replace `<version>` with the
version number in the downloaded filename. For development, use
`python -m pip install -r requirements.txt`.

```bash
python -m pip install "./colosseum_equipment-<version>-py3-none-any.whl"
```

This requires `colosseum-core` `>=0.18,<0.19` (threaded evidence queue and
portable artifact paths) and registers the `equipment` and `io`
namespaces through the `colosseum.plugins` entry point.

The default installation includes VISA, serial, FTDI, plotting, PyVISA-sim, and
IQ MAT export support.

## Usage

```python
import colosseum as col

def main() -> None:
    col.equipment.psu.set_voltage(psu_id=1, voltage=3.3)
    col.equipment.psu.set_output(psu_id=1, enabled=False)

# CLI: colosseum run my_rail.py -g examples/configs/config.sim.toml
# Or scan the lab: col.equipment.autoconfig()
```

## Transports

Most instrument resources open through pyVISA, including COM ports normalized to
ASRL. Native exceptions include B&K 8500 binary serial, Mini-Circuits RCM/ZTM
HTTP/Telnet/USB HID, and Tektronix USB RSA through `driver="rsa-api"` with the
separately installed vendor runtime. See
`examples/configs/config.native-protocols.toml`.
NI USB-6501 and USB-845x adapters load the installed NI-DAQmx / NI-845x
runtimes via ctypes. When `model` is omitted, identity queries select a
matching driver or the generic driver for the equipment kind. See the
[transport and driver guide](https://tps01.github.io/colosseum-equipment/api/autoconfig.html)
for fallback behavior and qualification status. Vendor adapter runtimes are
installed separately; see the [adapter guide](https://tps01.github.io/colosseum-equipment/api/io.html).

## Inventory coverage

Model registrations describe implemented command subsets. They do not prove
hardware qualification or support for every function. The
[support matrix](https://tps01.github.io/colosseum-equipment/api/autoconfig.html)
links the model-by-model limits and qualification evidence, including Linux
GPIB host setup (`GPIB0::<pad>::INSTR`, not `/dev/gpib0`), USB CDC vs USBTMC vs
`USB::RAW`, and opt-in `gpib_scan` autoconfig.

## Trace / waveform masks

Author masks offline with `tools/mask_editor.py` in colosseum-library. In procedures use
`speca` / `oscope` `apply_mask_setup` and `verify_mask`. See
[mask workflow guide](https://tps01.github.io/colosseum-equipment/guides/masks.html).

## Results

The plugin uses Colosseum's standard run artifacts. See the
[core output guide](https://tps01.github.io/colosseum-core/guides/output_artifacts.html)
for summaries, evidence queries, and opt-in reports.

## Develop

```bash
pip install -e ../colosseum-core
pip install -r requirements.txt
pytest
ruff check colosseum_equipment
mypy
```

For bounded SCPI parser fuzzing in Linux CI or Docker Desktop on Windows, see
[the fuzz fixture instructions](https://github.com/tps01/colosseum-equipment/blob/main/tests/fixtures/fuzz/README.md).
