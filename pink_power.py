"""One local snapshot or periodic console monitoring for Pink Power Monitor."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import diagnose


@dataclass(frozen=True)
class Reading:
    connection: str
    percent: int | None = None
    detail: str = ""
    cached: bool = False


def read_lamzu():
    probe = Path(__file__).with_name("lamzu_probe.py")
    output = subprocess.run(
        [sys.executable, "-X", "utf8", str(probe)], capture_output=True,
        encoding="utf-8", timeout=40, check=True,
    ).stdout.strip()
    if output == "Приёмник сообщает: мышь отключена":
        return Reading("отключена")
    match = re.fullmatch(r"Мышь подключена\. Заряд (\d{1,3})%", output)
    if match and int(match[1]) <= 100:
        return Reading("подключена", int(match[1]))
    return Reading("связь неизвестна", detail=output or "нет ответа")


def read_razer():
    errors = []
    rows = list(diagnose.pnp_rows(errors, razer_only=True))
    if len(rows) != 1:
        reason = "узел не найден" if not rows else "найдено несколько гарнитур"
        return Reading("связь неизвестна", detail=" · ".join([reason, *errors]))
    try:
        connections = diagnose.classic_connections()
    except (OSError, AttributeError) as exc:
        connections = {}
        errors.append(str(exc))
    device = diagnose.describe(rows[0], connections)
    if device["percent"] is None:
        errors.append(device["status"])
    return Reading(device["connection"], device["percent"], " · ".join(errors), cached=True)


PROVIDERS = {
    "LAMZU Atlantis Mini Champion · USB HID": read_lamzu,
    "Razer Kraken Kitty V2 BT · Windows PnP": read_razer,
}


def render(name, reading, history, now):
    fields = [name, reading.connection]
    if reading.percent is not None:
        if reading.cached:
            fields.append(f"последнее значение Windows {reading.percent}% (давность неизвестна)")
        else:
            fields.append(f"{reading.percent}%")
            history[name] = (reading.percent, now)
    elif name in history:
        percent, timestamp = history[name]
        fields.append(f"последнее чтение {percent}% в {timestamp}")
    if reading.detail:
        fields.append(reading.detail)
    return " · ".join(fields)


def snapshot(history):
    with ThreadPoolExecutor(max_workers=len(PROVIDERS)) as pool:
        pending = {pool.submit(read): name for name, read in PROVIDERS.items()}
        for future in as_completed(pending):
            name = pending[future]
            try:
                reading = future.result()
            except subprocess.TimeoutExpired:
                reading = Reading("связь неизвестна", detail="истекло время ожидания")
            except Exception as exc:
                # A failed device must not suppress the other device's result.
                reading = Reading("ошибка опроса", detail=str(exc))
            now = datetime.now().strftime("%d.%m %H:%M:%S")
            print(f"[{now}] {render(name, reading, history, now)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Pink Power Monitor")
    parser.add_argument("--watch", type=int, metavar="SECONDS",
                        help="повторять опрос через указанное число секунд (минимум 15)")
    args = parser.parse_args()
    if args.watch is not None and args.watch < 15:
        parser.error("Укажи интервал от 15 секунд.")
    if os.name != "nt":
        parser.error("Для опроса устройств требуется Windows.")
    history = {}
    while True:
        snapshot(history)
        if args.watch is None:
            return
        time.sleep(args.watch)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nОпрос остановлен.")
