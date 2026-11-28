
# -*- coding: utf-8 -*-
"""Frozen MS150 BootROM request builders and 4KiB/16KiB 0x7A test vectors.

No serial port is opened and no target flash is modified by this module.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass

PAGE_SIZE = 256
ERASE_SIZE = 4096
ALLOWED_7A_CHUNKS = (4096, 16384)


def xor_chk(data: bytes, init: int = 0xFF) -> int:
    value = init
    for byte in data:
        value ^= byte
    return value


def build_eb_request(address: int) -> bytes:
    if address < 0 or address > 0xFFFFFFFF:
        raise ValueError("Flash address must fit BE32")
    if address % PAGE_SIZE:
        raise ValueError("0xEB address must be 256-byte aligned")
    prefix = b"\xEB" + address.to_bytes(4, "big")
    return prefix + bytes((xor_chk(prefix),))


def validate_eb_response(response: bytes) -> bytes:
    if len(response) != PAGE_SIZE:
        raise ValueError(f"0xEB response must be exactly {PAGE_SIZE} bytes, got {len(response)}")
    # 0xEB data is opaque: 0x06/0x55/CR/LF inside the page are ordinary data.
    return response


@dataclass(frozen=True)
class Write7ABlock:
    address: int
    payload: bytes

    @property
    def header(self) -> bytes:
        if self.address < 0 or self.address > 0xFFFFFFFF:
            raise ValueError("Flash address must fit BE32")
        if self.address % PAGE_SIZE:
            raise ValueError("0x7A address must be 256-byte aligned")
        if not self.payload:
            raise ValueError("0x7A payload cannot be empty")
        return (b"\x7A" + self.address.to_bytes(4, "big")
                + len(self.payload).to_bytes(4, "big"))

    @property
    def tail(self) -> bytes:
        header = self.header
        return self.payload + bytes((xor_chk(header + self.payload),))

    @property
    def frame(self) -> bytes:
        return self.header + self.tail


def split_7a_blocks(base_address: int, image: bytes, block_size: int) -> list[Write7ABlock]:
    if block_size not in ALLOWED_7A_CHUNKS:
        raise ValueError(f"block_size must be one of {ALLOWED_7A_CHUNKS}")
    if base_address < 0 or base_address > 0xFFFFFFFF or base_address % PAGE_SIZE:
        raise ValueError("base_address must be a 256-byte-aligned BE32 address")
    if not image:
        raise ValueError("image cannot be empty")
    blocks = []
    for offset in range(0, len(image), block_size):
        payload = image[offset:offset + block_size]
        blocks.append(Write7ABlock(base_address + offset, payload))
    return blocks


def verify_7a_frame(frame: bytes) -> dict:
    if len(frame) < 10 or frame[0] != 0x7A:
        raise ValueError("not a complete 0x7A frame")
    address = int.from_bytes(frame[1:5], "big")
    declared = int.from_bytes(frame[5:9], "big")
    payload = frame[9:-1]
    if declared != len(payload):
        raise ValueError(f"LEN mismatch: declared={declared}, actual={len(payload)}")
    if address % PAGE_SIZE:
        raise ValueError("address is not 256-byte aligned")
    expected = xor_chk(frame[:-1])
    if frame[-1] != expected:
        raise ValueError(f"CHK mismatch: expected=0x{expected:02X}, actual=0x{frame[-1]:02X}")
    return {"address": address, "length": declared, "payload_sha256": hashlib.sha256(payload).hexdigest()}


def self_test() -> dict:
    results = []
    # Full-size single-block vectors prove the 9-byte header + payload + CHK layout.
    for block_size in ALLOWED_7A_CHUNKS:
        pattern = bytes(((i * 37 + 11) & 0xFF) for i in range(block_size))
        block = Write7ABlock(0x00100000, pattern)
        frame = block.frame
        parsed = verify_7a_frame(frame)
        assert len(block.header) == 9
        assert parsed["address"] == 0x00100000
        assert parsed["length"] == block_size
        assert frame[5:9] == block_size.to_bytes(4, "big")
        assert frame[-1] == xor_chk(frame[:-1])
        results.append({"profile": f"{block_size // 1024}KiB", "header_len": 9,
                        "payload_len": parsed["length"], "frame_len": len(frame),
                        "address": f"0x{parsed['address']:08X}",
                        "payload_sha256": parsed["payload_sha256"], "pass": True})

    # Multi-block + final short block; all non-final addresses remain 256B aligned.
    test_image = bytes((i * 13 + 7) & 0xFF for i in range(4096 + 16384 + 777))
    for block_size in ALLOWED_7A_CHUNKS:
        blocks = split_7a_blocks(0x00200000, test_image, block_size)
        rebuilt = b"".join(b.payload for b in blocks)
        assert rebuilt == test_image
        assert all(b.address % PAGE_SIZE == 0 for b in blocks)
        assert all(verify_7a_frame(b.frame)["length"] == len(b.payload) for b in blocks)
        results.append({"profile": f"{block_size // 1024}KiB-multi", "blocks": len(blocks),
                        "lengths": [len(b.payload) for b in blocks],
                        "rebuilt_sha256": hashlib.sha256(rebuilt).hexdigest(), "pass": True})

    eb = build_eb_request(0x00123400)
    assert eb == bytes.fromhex("EB 00 12 34 00 32")
    raw_page = bytes([0x06, 0x55, 0x0D, 0x0A]) * 64
    assert validate_eb_response(raw_page) == raw_page
    results.append({"profile": "EB-nonzero-address-vector", "request": eb.hex(" "),
                    "response_len": len(raw_page), "control_like_bytes_treated_as_data": True,
                    "pass": True})
    return {"vector_suite": "MS150-B5.0-Step3-v1", "results": results,
            "all_passed": all(x["pass"] for x in results)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args()
    result = self_test()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for item in result["results"]:
            print(f"{item['profile']}: PASS {item}")
        print("ALL VECTOR TESTS:", "PASS" if result["all_passed"] else "FAIL")
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

