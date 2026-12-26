# Tuya Wizard

**tuyawizard** is a powerful and interactive CLI tool and Python library designed to help you discover and manage devices registered on the Tuya Cloud. It simplifies the authentication process using QR code login via the Smart Life or Tuya Smart app.

---

## Features

- **Easy Authentication**: Support for QR code login using the Smart Life or Tuya Smart mobile apps.
- **Automatic Token Management**: Automatically handles and refreshes cloud tokens.
- **Device Discovery**: Fetches a comprehensive list of all registered devices and their details.
- **Flexible Usage**: Use it as a standalone CLI tool or integrate it into your own Python projects.
- **Refactored & Typed**: Modern Python implementation with type hints and improved error handling.

---

## Installation

Install the package via pip:

```bash
pip install tuyawizard
```

To enable the local network **scan** feature, install the optional dependency ([`tinytuya`](https://github.com/jasonacox/tinytuya)):

```bash
pip install "tuyawizard[scan]"
```

When `tuyawizard` was installed with `pipx`, inject it into the same venv instead:

```bash
pipx inject tuyawizard tinytuya
```

### `cryptography` (upstream missing dependency)

`tuyawizard` itself does not depend on `cryptography`, but the underlying [`tuya-device-sharing-sdk`](https://github.com/tuya/tuya-device-sharing-sdk) imports it without declaring it in its own requirements. If `ModuleNotFoundError: No module named 'cryptography'` appears at runtime, install it manually:

```bash
pip install cryptography
```

When `tuyawizard` was installed with `pipx`, inject it into the same venv instead:

```bash
pipx inject tuyawizard cryptography
```

(The bundled Windows `.exe` already includes it, so this only affects `pip`/`pipx`-installed setups.)

### Windows Executable

A pre-built single-file `tuyawizard.exe` is available on the [Releases page](https://github.com/3735943886/tuyawizard/releases/latest). Download `tuyawizard-windows.zip`, extract it, and run `tuyawizard.exe`. No Python install required; the `scan` feature is bundled.

> The executable is **not code-signed**, so Windows SmartScreen or antivirus software may warn on first run. Click **More info → Run anyway** to proceed.

---

## Quick Start (CLI)

You can run the wizard directly from your terminal:

```bash
python -m tuyawizard
```

### Command-line Options

| Option | Default | Description |
| :--- | :--- | :--- |
| `-device-file FILE` | `tuyadevices.json` | Path to save the discovered devices list (JSON). |
| `-credentials-file FILE` | `tuyacreds.json` | Path to load/save cloud authentication credentials (JSON). |
| `--postprocess` | `false` | Run postprocess after fetching devices. |
| `--postprocess-only` | `false` | Run postprocess only (skip wizard login/fetch). |
| `--postprocess-mode` | `all` | Select postprocess mode: `parent`, `scan`, `all`. |

### Post process
- **parent**: In the post‑process stage, the output JSON is adjusted so that each `subdevice` is properly linked to its parent device.
  Tuya Cloud leaves out the `local_key` of some gateways. Their sub-devices have the same key, so it is filled in from
  them: by the links of the previous device file if there is one, or when only one such gateway and one group of
  sub-devices are left. Otherwise nothing is guessed, and the gateways and sub-devices are logged.
  A gateway key filled in this way is marked `"local_key_inferred": true`; `gateway_groups(devices)` lists what is
  undecided or inferred, and `assign_gateway(devices, subdevice_id, gateway_id)` sets or corrects a link.
  From Python, pass the earlier list as `postprocess_devices(devices, mode, previous=old_devices)`.
- **scan**: The output JSON is enriched with `IP` and `version` details obtained through the realtime scanner (requires `tinytuya`).
  The scan listens on UDP ports 6666, 6667 and 7000. It fails with `LAN scan failed: ... Address already in use` while
  another program holds one of them without sharing it. On Linux they are shared only between programs of the same user,
  so a `rustuya-bridge` service running as its own user blocks the scan on that machine. Scan from another machine, or
  pass the bridge's results to `apply_scan_results` (see [below](#without-tinytuya-inject-your-own-scan-data)).

### Postprocess Examples

Run wizard and then postprocess:

```bash
python -m tuyawizard --postprocess
```

Run postprocess only:

```bash
python -m tuyawizard --postprocess-only
```

Run parent-only postprocess:

```bash
python -m tuyawizard --postprocess-only --postprocess-mode parent
```

Run scan-only postprocess:

```bash
python -m tuyawizard --postprocess-only --postprocess-mode scan
```

---

## Using as a Python Module

`tuyawizard` can also be imported and used as a module inside your own Python
project — fetch the device list from the Tuya cloud and, optionally, enrich
it with LAN scan data.

### With `tinytuya` installed

If `tinytuya` is installed, just call `postprocess_devices` after fetching —
it runs the LAN scan and merges the results in one step:

```python
from tuyawizard import TuyaWizard, postprocess_devices

tuya = TuyaWizard()
tuya.login_auto(user_code="YOUR_USER_CODE")
devices = tuya.fetch_devices()

postprocess_devices(devices, mode="scan")  # scans via tinytuya and merges
```

### Without `tinytuya` (inject your own scan data)

If `tinytuya` is not available but you already have `id`/`ip`(/`version`)
data collected from elsewhere (for example via `rustuya-bridge`), inject
those results directly. `version` is optional per item:

```python
from tuyawizard import TuyaWizard, apply_scan_results

tuya = TuyaWizard()
tuya.login_auto(user_code="YOUR_USER_CODE")
devices = tuya.fetch_devices()

scan_results = [
    {"id": "bf...01", "ip": "192.168.1.10"},
    {"id": "bf...02", "ip": "192.168.1.11", "version": "3.4"},
]
apply_scan_results(devices, scan_results)
```

### Lifecycle and cleanup (`close()` / context manager, v0.1.9+)

The underlying [`tuya_sharing` SDK](https://github.com/tuya/tuya-device-sharing-sdk) does not fully tear down on `Manager.unload()` — its `requests.Session` connection pool is left open, and the optional `SharingMQ` background thread (if started) is not stopped. Long-running consumers that build a fresh `TuyaWizard` per operation will accumulate state (rustuya-manager observed **~750-950 KB RSS per cycle, never reclaimed**).

Use the context-manager form to make teardown deterministic:

```python
from tuyawizard import TuyaWizard

with TuyaWizard() as tuya:
    tuya.login_auto(user_code="YOUR_USER_CODE")
    devices = tuya.fetch_devices()
# close() is called on exit — sessions closed, MQ thread joined.
# Saved tokens stay valid so the next run can skip the QR scan.
```

Or call `close()` explicitly from a `finally` block. It is idempotent and safe before `login_auto()` (partial-construction tolerant).

**`revoke_terminal` (default `False`)**: by default `close()` only releases local resources. The cloud-side access/refresh tokens stored in `info_file` remain valid so the next `TuyaWizard` invocation can skip the QR scan. Only pass `close(revoke_terminal=True)` on an **explicit logout** where the saved credentials should be invalidated — this triggers `Manager.unload()` which POSTs to Tuya's `/v1.0/m/token/terminal/expire` endpoint and kills the tokens server-side. Long-running services that reuse the credentials file across runs must leave the default; otherwise every subsequent run will hit the QR fallback.

---

## How to get User Code

1. Open the **Smart Life** or **Tuya Smart** app.
2. Go to **Me** (Profile) tab.
3. Tap on the **Settings** icon in the top right corner.
4. Go to **Account and Security**.
5. You will find your **User Code** (or Account ID) there.

---

## Output Files

- **`tuyacreds.json`**: Contains sensitive authentication tokens and endpoint information. Keep this file secure.
- **`tuyadevices.json`**: A structured JSON list of all your Tuya devices and their properties.

---

## Notes

- **Client Credentials**: This tool currently uses temporary Home Assistant client credentials. These are intended to be replaced when official 3rd-party developer credentials become more widely available.
- **Python Version**: Requires Python 3.10 or higher.

---

## License

This project is licensed under the MIT License.
