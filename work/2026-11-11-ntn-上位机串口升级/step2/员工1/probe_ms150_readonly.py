"""Read-only MS150 B5.0 check over a direct UART connection."""
import argparse
import hashlib
from pathlib import Path
import sys
import time

from serial import Serial, SerialException
from serial.tools.list_ports import comports


def read_exact(port, length, timeout):
    deadline = time.monotonic() + timeout
    data = bytearray()
    while len(data) < length and time.monotonic() < deadline:
        data.extend(port.read(length - len(data)))
    if len(data) != length:
        raise RuntimeError(f"Expected {length} response bytes, got {len(data)}")
    return bytes(data)


def exchange(port, command, size):
    if port.write(command) != len(command):
        raise RuntimeError("Short serial write")
    port.flush()
    return read_exact(port, size, 2)


def read_page(port, address):
    header = b"\xeb" + address.to_bytes(4, "big")
    check = 0xff
    for byte in header:
        check ^= byte
    return exchange(port, header + bytes([check]), 256)


def probe(port, pages):
    consecutive = 0
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        received = port.read(1)
        if not received:
            continue
        consecutive = consecutive + 1 if received == b"U" else 0
        if consecutive == 3:
            break
    else:
        raise RuntimeError("BootROM did not emit three consecutive U bytes")

    port.write(b"\xc0\x3f")
    port.flush()
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        byte = read_exact(port, 1, 1)
        if byte != b"U":
            break
    else:
        raise RuntimeError("BootROM did not acknowledge C0 3F")
    version = byte + read_exact(port, 1, 1)
    if version != b"\x05\x00":
        raise RuntimeError(f"Unexpected BootROM version: {version.hex(' ')}")
    if exchange(port, b"\x46\xb9", 1) != b"\x06":
        raise RuntimeError("QSPI initializer did not return 06")
    table = read_page(port, 0)
    if table[:8] != bytes.fromhex("7c3f359e83c0ca61"):
        raise RuntimeError("ST1000 partition table magic mismatch")
    start = int.from_bytes(table[0x70:0x74], "little")
    if start != 0x28000:
        raise RuntimeError(f"Unexpected E31 base: {start:#x}")
    data = b"".join(read_page(port, start + page * 256) for page in range(pages))
    if data[:256] == table or read_page(port, start) != data[:256]:
        raise RuntimeError("Nonzero E31 page could not be confirmed")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="List visible serial ports")
    parser.add_argument("--port", help="Direct MS150 UART port, such as COM8")
    parser.add_argument("--pages", type=int, choices=(1, 16, 64), default=16)
    parser.add_argument("--reference", type=Path, help="E31 BIN for a confirmed matching version")
    args = parser.parse_args()
    if args.list:
        for port in comports():
            print(f"{port.device} {port.description}")
        return 0
    if not args.port:
        parser.error("--port or --list is required")
    try:
        with Serial(baudrate=115200, bytesize=8, parity="N", stopbits=1,
                    timeout=0.1, write_timeout=2) as port:
            port.port = args.port
            port.dtr = False
            port.rts = False
            port.open()
            data = probe(port, args.pages)
        print(f"BootROM B5.0, nonzero E31 read: {len(data)} B")
        print(f"SHA-256: {hashlib.sha256(data).hexdigest()}")
        if args.reference:
            with args.reference.open("rb") as reference:
                if reference.read(len(data)) != data:
                    raise RuntimeError("E31 readback differs from the provided image")
            print("E31 readback matches the provided image")
        print("Release BOOT and reset the module to return to normal mode.")
        return 0
    except (OSError, SerialException, RuntimeError) as error:
        print(f"Probe failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
