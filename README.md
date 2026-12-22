# Polaris Dial Test Tool (1P)

Desktop tool (PyQt5) for dial testing single-phase meters on a test bench. It checks the meters over their COM ports, takes initial and final readings, compares the difference with the calculated dosage, and writes an Excel report.

This document covers **1P only**.

## Requirements

- Windows PC with one COM port per meter
- Python 3 (developed with 3.12)
- The packages in `requirements.txt`, plus `pyserial`
- The `gp_node` package on the Python path (imported by the meter communication scripts)

## Install and run

```powershell
pip install -r requirements.txt pyserial
python dial_test_tool.py
```

To run the packaged `.exe`, keep these next to it:

```
config.json
test_points_1p.enc
```

`Log/` and `Reports/` are created in the same folder as needed.

## Using the tool

### 1. Open bench

Enter the operator name, select the bench number and choose bench type **1P**.

### 2. Meter check

1. Every COM port on the PC is listed. Tick the ports that have a meter. Use **Refresh COM ports** for ports plugged in later.
2. Press **Check COM ports**. For each meter the tool reads the PCBA serial, meter serial number, mode (Forward / Net), DIP and relay mode.
3. Check the **Connected** column:

| Value | Meaning | Used in tests |
|---|---|---|
| Yes | All data was read | Yes |
| Partial | The meter answered, but some data is missing (see the tooltip) | No |
| No | The meter could not be checked (see **View issues**) | No |

4. Press **Go to test points**.

**Meter settings** (optional, applied to every ready meter after a confirmation):

| Setting | Options | Notes |
|---|---|---|
| DIP | 15, 30 or 60 minutes | Read back to confirm. Not allowed once a test point is Done; press **New batch** first. |
| Relay mode | 0 or 5 | Read back to confirm. |
| Clock (RTC) | Set to PC time | Check the PC clock first. |

### 3. Run a test point

1. Select a test point and press **Start Test**.
2. The initial energy reading is taken. Meters that fail to read are listed and left out of this test point.
3. In the **Set bench** popup, set the bench to the values shown, switch it on and press **Bench ready**.
4. If the test point has **MD reset** enabled, the MD is reset. The initial MD is then read.
5. The timer runs for the **DIP** duration.
6. The final reading is taken when the timer ends.

**Take final read now** ends the test early; the report marks it **EARLY READ**. **Stop Test** discards the readings so the test point can be run again.

### 4. Report

When all test points are Done the report page opens. **View report** opens it earlier, once at least one test point is Done. Press **Export Excel**.

- **New batch**: next set of meters on the same bench. Results are cleared, so export first.
- **New session**: start again from **Open bench**.

## Test rules

### DIP

- The DIP is read from the meters. There is no default.
- The DIP of the first ready meter (in COM port order) is used for all test points. Meters with a different DIP are shown in the status banner.
- Without a DIP, MD values are `NA` and a test cannot be started.

### Bench ready timing

DIP periods are aligned to the clock (DIP 30: 12:00–12:30, 12:30–13:00, ...). The test time plus 1 minute must fit in the current period:

```
latest = period end - (test time + 1 minute)
valid when Bench ready is pressed before latest
```

Example: DIP 30, test time 10 min, period 12:30–13:00. Bench ready must be pressed before **12:49:00**.

- Pressed too late: the test is invalid. Press **Start Test** again.
- If test time + 1 minute is not shorter than the DIP, the test cannot be started. Reduce the test time or increase the DIP.

The **test time** is used only for the reference (dosage) values. The timer always runs for the DIP.

### Dosage

```
hours = test time / 60
kVAh  = V x I / 1000 x hours        (Lead PF: kVAh = kWh)
kWh   = V x I / 1000 x hours x PF
kVArh = V x I / 1000 x hours x sin(acos(PF))
MD    = energy x 60 / DIP
```

For **Lag+Lead** test points, kVAh is always `V x I / 1000 x hours`.

### Error and result

```
difference = final - initial
% error    = (difference - dosage) / dosage x 100
```

- For MD registers on a test point **without** MD reset, the final MD is used as the difference.
- A meter passes a test point when every checked register is within the limit. A checked register with no value, or a failed read, is a FAIL.

### Registers checked

| Meter mode | Test direction | Energy and MD | Reactive (Lag) | Reactive (Lead, Lag+Lead) |
|---|---|---|---|---|
| Forward | Import or Export | Import kWh, kVAh, MD kW, MD kVA | Q1 | Q4 |
| Net | Import | Import kWh, kVAh, MD kW, MD kVA | Q1 | Q4 |
| Net | Export | Export kWh, kVAh, MD kW, MD kVA | Q3 | Q2 |

These are the registers assigned to test points added or edited in the tool.

## Test points

1P test points are stored encrypted in `test_points_1p.enc`.

**In the tool:** press **View all test points** to add, edit or remove them. Each has a channel (Phase / Neutral), direction (Import / Export), voltage, current, PF, PF type (Lag / Lead / Lag+Lead), test time and MD reset option.

**From the command line** (asks for the password):

```powershell
python config.py view test_points_1p.enc
python config.py edit test_points_1p.enc
python config.py change-password
```

`change-password` applies to every encrypted test point file listed in `config.json`.

> The encryption only stops casual opening. The software's own key is in `config.py`, so anyone with the source code can decrypt the files.

## Configuration (`config.json`)

```json
{
  "log_mode": "info",
  "batch_size": 24,
  "benches": ["Bench 1", "Bench 2"],
  "test_points": { "1P": "test_points_1p.enc" },
  "limits_percent": { "default": 2.0 }
}
```

| Key | Description |
|---|---|
| `log_mode` | `info`, `debug` (adds raw meter frames and all test point values) or `off` |
| `batch_size` | Number of meters processed in parallel (default 24) |
| `benches` | Bench names shown in **Open bench** |
| `test_points` | Test point file for each bench type |
| `limits_percent` | Pass limit in ±%. `default` applies to all registers; a register key overrides it |

Register keys: `kwh_imp`, `kvah_imp`, `kvarh_q1`, `kvarh_q4`, `md_kw_imp`, `md_kva_imp`, `kwh_exp`, `kvah_exp`, `kvarh_q3`, `kvarh_q2`, `md_kw_exp`, `md_kva_exp`.

## Output

### Excel report

Saved as `Reports/1P_Dial_Test_<Bench>_<YYYY-MM-DD_HHMM>.xlsx`:

- **Summary** sheet: kWh % error per test point, overall PASS / FAIL and failed registers for each meter
- One sheet per Done test point: dosage, initial, final, difference and % error (live formulas)

The **From / To** times are the start and end of the DIP period of the test.

If you set per-register limits, PASS / FAIL results use them, but the `Limit ±%` cell and the % error cell colouring use only the `default` limit.

### Logs

`Log/dial_test_<YYYY-MM-DD>.log`, one file per day. `config.json` is written to the log at every start.

## Build the executable

```powershell
pip install pyinstaller
pyinstaller --onefile --name dial_test --icon assets/icon.ico --add-data "assets;assets" dial_test_tool.py
```

The `.exe` is created in `dist/`. Copy `config.json` and `test_points_1p.enc` next to it.

## Project layout

| Path | Purpose |
|---|---|
| `dial_test_tool.py` | UI and test flow |
| `dial_core.py` | Registers, dosage, error and pass/fail calculations |
| `meter_io.py` | Meter access layer |
| `report_writer.py` | Excel report |
| `config.py` | Reads and writes config and encrypted test point files |
| `log_setup.py` | Logging |
| `scripts/check_com/` | COM port check: serial numbers and meter mode |
| `scripts/meter_energy/` | Energy, MD, DIP, relay mode and RTC commands |
| `scripts/utils/` | Serial communication |
| `assets/` | Logo and icons |

## Troubleshooting

| Problem | What to check |
|---|---|
| No COM port found | Connect the meters and press **Refresh COM ports** |
| COM port could not be opened | Close other programs using the port; reconnect the cable |
| No data received | Meter cable and power |
| DIP not read | Run **Check COM ports** again and check the log |
| Invalid DIP time | Start the test again early in the next DIP period |
| Export failed | Close the report if it is open in Excel |
