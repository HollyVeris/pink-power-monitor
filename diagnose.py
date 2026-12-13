"""One-shot peripheral diagnostics for Windows 11."""
import argparse
import asyncio
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

# Enumerate known devnodes including historical entries. Read properties once per node.
SNAPSHOT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
try {
if ($razerOnly) {
    $devices = Get-PnpDevice | Where-Object { $_.FriendlyName -eq 'Razer Kraken Kitty V2 BT Hands-Free AG' }
    $initialPresent = $null
} else {
    $initialPresent = $true
    $devices = Get-PnpDevice -PresentOnly | Where-Object {
    $_.InstanceId -match '^(USB|HID|BTHENUM|BTHLEDEVICE|BTHLE|BTH)\\' -or
    $_.Class -in @('Bluetooth','HIDClass','USB','Mouse','AudioEndpoint','MEDIA')
}
}
foreach ($d in $devices) {
    [pscustomobject]@{name=$d.FriendlyName; id=$d.InstanceId; category=$d.Class;
        present=$initialPresent; battery=$null; container=$null; error='Свойства не проверены'} |
        ConvertTo-Json -Compress
}
[Console]::Out.Flush()
foreach ($d in ($devices | Sort-Object { $_.InstanceId -notmatch '^BTH' })) {
    $battery = $null
    $present = $initialPresent
    $container = $null
    $failure = $null
    try {
        foreach ($p in (Get-PnpDeviceProperty -InstanceId $d.InstanceId)) {
            switch ($p.KeyName) {
                'DEVPKEY_Device_IsPresent' { $present = $p.Data }
                'DEVPKEY_Device_ContainerId' { $container = [string]$p.Data }
                '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2' { $battery = $p.Data }
                'DEVPKEY_Bluetooth_BatteryLevel' { $battery = $p.Data }
            }
        }
    } catch { $failure = $_.Exception.Message }
    [pscustomobject]@{name=$d.FriendlyName; id=$d.InstanceId; category=$d.Class;
        present=$present; battery=$battery; container=$container; error=$failure} | ConvertTo-Json -Compress
}

} catch {
    [Console]::Error.WriteLine(($_.Exception.Message + " [" + $_.FullyQualifiedErrorId + "]"))
    exit 1
}
"""


def pnp_rows(errors, razer_only=False):
    script = ("$razerOnly = $true\n" if razer_only else "$razerOnly = $false\n") + SNAPSHOT
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    try:
        result = subprocess.run(
            [str(Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), capture_output=True, timeout=45, check=False,
        )
        output = result.stdout
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or b""
        output = output[:output.rfind(b"\n") + 1]
        errors.append("PnP: истёк лимит 45 секунд, сохранены полученные строки.")
    else:
        if result.returncode:
            detail = result.stderr.strip().decode("utf-8", "replace")
            errors.append(f"PowerShell (код {result.returncode}): {detail or 'сообщение отсутствует'}")
    rows = {}
    for line in output.decode("utf-8-sig").split("\n"):
        if line.strip():
            row = json.loads(line)
            rows[row["id"]] = row
    return rows.values()


def classic_connections():
    """Snapshot Windows Classic Bluetooth link flags without initiating discovery."""
    import ctypes as c
    from ctypes import wintypes as w

    class Device(c.Structure):
        _fields_ = [("size", w.DWORD), ("address", c.c_ulonglong), ("kind", w.DWORD),
                    ("connected", w.BOOL), ("remembered", w.BOOL), ("paired", w.BOOL),
                    ("seen", w.WORD * 8), ("used", w.WORD * 8), ("name", w.WCHAR * 248)]

    class Search(c.Structure):
        _fields_ = [("size", w.DWORD), ("paired", w.BOOL), ("remembered", w.BOOL),
                    ("unknown", w.BOOL), ("connected", w.BOOL), ("inquiry", w.BOOL),
                    ("timeout", w.BYTE), ("radio", w.HANDLE)]

    api = c.WinDLL("bthprops.cpl", use_last_error=True)
    first = api.BluetoothFindFirstDevice
    first.argtypes = [c.POINTER(Search), c.POINTER(Device)]
    first.restype = w.HANDLE
    following = api.BluetoothFindNextDevice
    following.argtypes = [w.HANDLE, c.POINTER(Device)]
    api.BluetoothFindDeviceClose.argtypes = [w.HANDLE]
    search = Search(c.sizeof(Search), True, True, True, True, False, 0, None)
    device = Device(c.sizeof(Device))
    handle = first(c.byref(search), c.byref(device))
    flags = {}
    if handle:
        try:
            while True:
                address = f"{device.address:012X}"
                flags[address] = flags.get(address, False) or bool(device.connected)
                if not following(handle, c.byref(device)):
                    break
            code = c.get_last_error()
        finally:
            api.BluetoothFindDeviceClose(handle)
    else:
        code = c.get_last_error()
    if code != 259:  # ERROR_NO_MORE_ITEMS
        raise c.WinError(code)
    return flags


def describe(row, connections=None):
    bus = row["id"].partition("\\")[0].upper()
    transport = {"BTHENUM": "Bluetooth Classic", "BTHLE": "BLE",
                 "BTHLEDEVICE": "BLE", "BTH": "Bluetooth",
                 "HID": "HID (транспорт неизвестен)"}.get(bus, bus)
    value = row["battery"]
    status = "свойство заряда отсутствует"
    percent = None
    if row["error"]:
        status = row["error"]
    elif row["present"] is False:
        status = "узел отсутствует"
    elif type(value) is int and 0 <= value <= 100:
        percent = value
        status = f"{value}% по данным Windows, давность неизвестна"
    elif value is not None:
        status = "некорректное значение"
    connection = "неизвестно"
    if bus == "BTHENUM" and connections:
        match = re.search(r"&([0-9A-F]{12})_C[0-9A-F]+$", row["id"], re.I)
        if match and match[1].upper() in connections:
            connection = "подключено" if connections[match[1].upper()] else "отключено"
    return dict(name=row["name"] or row["id"], transport=transport,
                percent=percent, measured_at=None,
                source="Windows PnP", status=status, present=row["present"],
                connection=connection, instance_id=row["id"],
                container=row["container"], error=row["error"])


async def probe(address):
    from bleak import BleakClient, BleakScanner
    from bleak.exc import BleakError

    row = dict(name=address, transport="BLE", percent=None, source="GATT 180F/2A19",
               connection="неизвестно", last_success=None)
    try:
        device = await BleakScanner.find_device_by_address(address, timeout=6)
        if device is None:
            return dict(row, status="не обнаружено в окне сканирования")
        row["name"] = device.name or address
        async with BleakClient(device, timeout=12) as client:
            row["connection"] = "подключено во время проверки"
            results = []
            for service in client.services:
                if service.uuid.lower() != "0000180f-0000-1000-8000-00805f9b34fb":
                    continue
                for char in service.characteristics:
                    if char.uuid.lower() != "00002a19-0000-1000-8000-00805f9b34fb":
                        continue
                    data = await client.read_gatt_char(char, use_cached=False)
                    if len(data) != 1 or data[0] > 100:
                        return dict(row, status="некорректный ответ GATT")
                    results.append(dict(row, percent=data[0], handle=char.handle,
                                        last_success=datetime.now(timezone.utc).isoformat(),
                                        status="прочитано"))
            return results or dict(row, status="стандартная характеристика отсутствует")
    except (BleakError, OSError, TimeoutError) as exc:
        return dict(row, status="ошибка BLE", error=str(exc))


def public_report(report):
    """Only share battery and link state, never identifiers or raw OS messages."""
    safe = []
    for item in report["devices"]:
        level = item.get("percent")
        safe.append({
            "source": item.get("source"),
            "connection": item.get("connection"),
            "percent": level if type(level) is int and 0 <= level <= 100 else None,
            "error": bool(item.get("error")),
        })
    return {"devices": safe, "error_count": len(report["errors"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ble", metavar="ADDRESS", action="append", default=[],
                        help="однократно искать адрес и прочитать Battery Service")
    parser.add_argument("--razer", action="store_true", help="проверить только Kraken Kitty V2 BT")
    args = parser.parse_args()
    report = dict(
                  observed_at=datetime.now(timezone.utc).isoformat(), devices=[], errors=[])
    if sys.platform != "win32":
        report["errors"].append("Для доступа к устройствам нужен запуск на Windows.")
    else:
        try:
            rows = list(pnp_rows(report["errors"], args.razer))
            if args.razer and not rows:
                report["errors"].append("Узел Kraken Kitty V2 BT Hands-Free AG не найден в снимке.")
            try:
                connections = classic_connections()
            except (OSError, AttributeError) as exc:
                connections = {}
                report["errors"].append(f"Bluetooth Classic: {exc}")
            report["devices"].extend(describe(row, connections) for row in rows)
        except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
            report["errors"].append(f"PnP: {exc}")
        for address in args.ble:
            try:
                result = asyncio.run(asyncio.wait_for(probe(address), timeout=35))
                report["devices"].extend(result if isinstance(result, list) else [result])
            except (ImportError, TimeoutError, OSError, RuntimeError) as exc:
                report["errors"].append(f"BLE {address}: {type(exc).__name__} {exc}")
    print(json.dumps(public_report(report), ensure_ascii=False, indent=2))
    return int(bool(report["errors"]))


if __name__ == "__main__":
    sys.exit(main())
