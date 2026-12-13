"""One-shot diagnostic for the LAMZU 1K Champion Receiver on Windows."""
import ctypes as c
from ctypes import wintypes as w
import json
import os
import subprocess
import sys
import time
from uuid import UUID

TARGET = "vid_3554&pid_f50d"
HID_GUID = UUID("4d1e55b2-f16f-11cf-88cb-001111000030").bytes_le


def paths():
    cfg = c.WinDLL("cfgmgr32")
    guid = c.create_string_buffer(HID_GUID)
    size = w.ULONG()
    for _ in range(3):
        rc = cfg.CM_Get_Device_Interface_List_SizeW(c.byref(size), guid, None, 0)
        if rc:
            raise RuntimeError(f"Ошибка перечисления HID: {rc}")
        buf = c.create_unicode_buffer(size.value)
        rc = cfg.CM_Get_Device_Interface_ListW(guid, None, buf, size, 0)
        if rc == 0:
            return [p for p in buf[:].split("\0") if TARGET in p.lower()]
        if rc != 0x1a:  # CR_BUFFER_SMALL: inventory changed between calls
            break
    raise RuntimeError(f"Ошибка списка HID: {rc}")


def valid(data, cmd):
    return (len(data) >= 17 and data[:2] == bytes([8, cmd])
            and sum(data[:17]) % 256 == 0x55)


def inspect(path):
    if path not in paths():
        return "Приёмник исчез"
    kernel = c.WinDLL("kernel32", use_last_error=True)
    hid = c.WinDLL("hid")
    kernel.CreateFileW.restype = w.HANDLE
    def open_handle(access):
        handle = kernel.CreateFileW(path, access, 3, None, 3, 0, None)
        if handle == c.c_void_p(-1).value:
            raise c.WinError(c.get_last_error())
        return w.HANDLE(handle)

    handle = open_handle(0)
    try:
        pre = c.c_void_p()
        if not hid.HidD_GetPreparsedData(handle, c.byref(pre)):
            return "Дескриптор недоступен"
        try:
            caps = (c.c_ushort * 32)()  # HIDP_CAPS: 32 USHORT fields
            if hid.HidP_GetCaps(pre, caps) != 0x110000:
                return "Ошибка чтения HIDP_CAPS"
        finally:
            hid.HidD_FreePreparsedData(pre)
    finally:
        kernel.CloseHandle(handle)

    usage, page, in_len, out_len = caps[:4]
    if page < 0xff00 or min(in_len, out_len) < 17:
        return None
    handle = open_handle(0xc0000000)
    def query(cmd):
        packet = bytearray(out_len)
        packet[:2] = bytes([8, cmd])
        packet[16] = (0x55 - sum(packet[:16])) % 256
        count = w.DWORD()
        hid.HidD_FlushQueue(handle)
        if not kernel.WriteFile(handle, bytes(packet), out_len, c.byref(count), None):
            raise c.WinError(c.get_last_error())
        if count.value != out_len:
            raise RuntimeError("Неполная отправка запроса")
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            buf = c.create_string_buffer(in_len)
            if not kernel.ReadFile(handle, buf, in_len, c.byref(count), None):
                raise c.WinError(c.get_last_error())
            data = buf.raw[:count.value]
            if valid(data, cmd):
                return data
        raise RuntimeError("Нет ответа с верной контрольной суммой")
    try:
        state = query(3)[6]
        if state == 0:
            return "Приёмник сообщает: мышь отключена"
        if state != 1:
            return f"Неизвестный код состояния {state}"
        battery = query(4)
        if battery[6] > 100:
            return "Мышь подключена, некорректный процент"
        return f"Мышь подключена. Заряд {battery[6]}%"
    finally:
        kernel.CloseHandle(handle)


def main():
    if os.name != "nt":
        print("Для проверки нужен Windows-ПК с приёмником LAMZU.")
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--collection":
        try:
            result = inspect(sys.argv[2])
        except (OSError, RuntimeError) as exc:
            result = str(exc)
        print(json.dumps(result))
        return
    found = paths()
    if not found:
        print("HID-интерфейсы приёмника LAMZU 3554:F50D не найдены.")
        return
    notes = []
    for path in found:
        try:
            process = subprocess.run([sys.executable, __file__, "--collection", path],
                                     capture_output=True, timeout=4, check=True)
            result = json.loads(process.stdout)
        except subprocess.TimeoutExpired:
            result = "Интерфейс не ответил за 4 секунды"
        if result:
            if result.startswith(("Мышь подключена", "Приёмник сообщает")):
                print(result)
                return
            notes.append(result)
    print("Приёмник найден. Заряд получить не удалось.")
    print("\n".join(dict.fromkeys(notes)) or "Нет подходящей HID-коллекции.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        print(f"Ошибка диагностики: {error}")
