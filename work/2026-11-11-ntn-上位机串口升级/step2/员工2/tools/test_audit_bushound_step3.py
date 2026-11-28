# -*- coding: utf-8 -*-
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_bushound_step3 import (
    audit_capture, xor_chk, C0_TX, C0_RX, REG_TX_1, REG_TX_2, REG_RX_1, REG_RX_2
)

HEADER = "------  -----  " + ("-" * 102) + "  " + ("-" * 32) + "  " + ("-" * 18)
SPANS = [m.span() for m in __import__('re').finditer(r"-+", HEADER)]
DATA_START, DATA_END = SPANS[2]


def event_lines(phase, data, pos):
    rows = []
    chunks = [data[i:i+16] for i in range(0, len(data), 16)] or [b""]
    for i, chunk in enumerate(chunks):
        dev = "  57" if i == 0 else ""
        ph = phase if i == 0 else ""
        prefix = f"{dev:>6}  {ph:<5}  "
        data_text = " ".join(f"{b:02x}" for b in chunk)
        rows.append(prefix + f"{data_text:<102}" + "  " + f"{'':<32}" + "  " + (pos if i == 0 else ""))
    return rows


def command_pair(tx, rx, idx):
    return event_lines("OUT", tx, f"{idx}.1.0") + event_lines("IN", rx, f"{idx}.2.0")


def main():
    lines = ["Bus Hound 6.00 synthetic capture", "", HEADER]
    n = 1
    lines += command_pair(C0_TX, C0_RX, n); n += 1
    lines += command_pair(bytes.fromhex("46 B9"), b"\x06", n); n += 1
    lines += command_pair(REG_TX_1, REG_RX_1, n); n += 1
    lines += command_pair(REG_TX_2, REG_RX_2, n); n += 1
    lines += command_pair(bytes.fromhex("55 AA"), b"\x06", n); n += 1
    lines += command_pair(bytes.fromhex("50 09 A6"), b"\x06", n); n += 1

    # Synthetic erase stays inside the known E31 firmware partition.
    erase_prefix = b"\x20" + (0x00028000).to_bytes(4, "big")
    erase = erase_prefix + bytes((xor_chk(erase_prefix),))
    lines += command_pair(erase, b"\x06", n); n += 1

    # 4KiB 0x7A payload at the E31 partition base.
    payload4 = bytes((i * 7 + 3) & 0xFF for i in range(4096))
    header4 = b"\x7A" + (0x00028000).to_bytes(4, "big") + len(payload4).to_bytes(4, "big")
    chk4 = bytes((xor_chk(header4 + payload4),))
    lines += event_lines("OUT", header4, f"{n}.1.0"); n += 1
    lines += event_lines("OUT", payload4 + chk4, f"{n}.1.0"); n += 1
    lines += event_lines("IN", b"\x06", f"{n}.2.0"); n += 1

    # 16KiB 0x7A payload immediately after the first 4KiB.
    payload16 = bytes((i * 11 + 5) & 0xFF for i in range(16384))
    header16 = b"\x7A" + (0x00029000).to_bytes(4, "big") + len(payload16).to_bytes(4, "big")
    chk16 = bytes((xor_chk(header16 + payload16),))
    lines += event_lines("OUT", header16, f"{n}.1.0"); n += 1
    lines += event_lines("OUT", payload16 + chk16, f"{n}.1.0"); n += 1
    lines += event_lines("IN", b"\x06", f"{n}.2.0"); n += 1

    # Non-zero E31 page read: control-looking bytes are raw Flash data.
    eb_addr = 0x00028000
    eb_prefix = b"\xEB" + eb_addr.to_bytes(4, "big")
    eb_request = eb_prefix + bytes((xor_chk(eb_prefix),))
    eb_page = bytes([0x06, 0x55, 0x0D, 0x0A]) * 64
    lines += command_pair(eb_request, eb_page, n); n += 1

    table_before = bytearray([0xFF] * 256)
    table_before[0xE8:0xEC] = (0x11223344).to_bytes(4, "little")
    eb0_prefix = b"\xEB" + bytes(4)
    eb0_request = eb0_prefix + bytes((xor_chk(eb0_prefix),))
    lines += command_pair(eb0_request, bytes(table_before), n); n += 1
    table_after = bytearray(table_before)
    table_after[0xE8:0xEC] = (0x55667788).to_bytes(4, "little")
    tx32_prefix = b"\x32" + bytes(4) + bytes(table_after)
    tx32 = tx32_prefix + bytes((xor_chk(tx32_prefix),))
    lines += command_pair(tx32, b"\x06", n); n += 1

    with tempfile.TemporaryDirectory() as tmp:
        capture = Path(tmp) / "synthetic.txt"
        capture.write_text("\n".join(lines) + "\n", encoding="latin1")
        result = audit_capture("e31", capture, None)
        failed = [x for x in result["assertions"] if not x["pass"]]
        if failed:
            raise AssertionError(f"Synthetic audit failed: {failed}")
        assert result["reg_writes_count"] == 2
        assert result["c0_rx"] == ["05 00"]
        assert result["captured_7a_lengths"] == [4096, 16384]
        assert result["captured_7a_4k_seen"] is True
        assert result["captured_7a_16k_seen"] is True
        assert result["eb_nonzero_read_seen"] is True
        assert any(x["addr"] == "0x00028000" for x in result["eb_reads"])
        assert any(x["addr"] == "0x00000000" for x in result["eb_reads"])
        assert result["table_audit"]["changed_offsets"] == ["0xE8", "0xE9", "0xEA", "0xEB"]
        print(f"Synthetic parser/audit PASS: {len(result['assertions'])} assertions")


if __name__ == "__main__":
    main()
