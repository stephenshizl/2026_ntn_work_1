#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build and verify real-image MS150 E31 Flash test plans.

This tool does not open a serial port and does not erase/write a device.
It plans 0x20/0xD8 erase, 4KiB/16KiB 0x7A writes, and 0xEB readback
against the protocol-defined E31 firmware partition only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

PAGE_SIZE = 256
SECTOR_SIZE = 4096
BLOCK64K = 65536
E31_BASE = 0x00028000
E31_SIZE = 0x00380000
E31_END = E31_BASE + E31_SIZE
CA034_E31_LENGTH = 2_509_271
CA034_E31_SHA256 = "020a16241006c5b7267fc851435d7b10f1ddef5ccd8a0ca0e1f50ef6b77472b0"
ALLOWED_7A_BLOCKS = (4096, 16384)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def xor_chk(data: bytes, init: int = 0xFF) -> int:
    value = init
    for byte in data:
        value ^= byte
    return value


def round_up(value: int, alignment: int) -> int:
    if value < 0 or alignment <= 0:
        raise ValueError("value must be >= 0 and alignment must be > 0")
    return ((value + alignment - 1) // alignment) * alignment


def build_erase_plan(base_address: int, image_length: int) -> list[dict]:
    if base_address % SECTOR_SIZE:
        raise ValueError("E31 erase base must be 4KiB aligned")
    if image_length <= 0:
        raise ValueError("image must not be empty")
    erase_length = round_up(image_length, SECTOR_SIZE)
    end_address = base_address + erase_length
    if base_address < E31_BASE or end_address > E31_END:
        raise ValueError(
            f"erase range [0x{base_address:08X},0x{end_address:08X}) "
            f"outside E31 partition [0x{E31_BASE:08X},0x{E31_END:08X})"
        )

    operations = []
    cursor = base_address
    while cursor < end_address:
        if cursor % BLOCK64K == 0 and end_address - cursor >= BLOCK64K:
            opcode, length = 0xD8, BLOCK64K
        else:
            opcode, length = 0x20, SECTOR_SIZE
        prefix = bytes((opcode,)) + cursor.to_bytes(4, "big")
        operations.append({
            "opcode": f"0x{opcode:02X}",
            "address": f"0x{cursor:08X}",
            "length": length,
            "request_hex": (prefix + bytes((xor_chk(prefix),))).hex(" ").upper(),
        })
        cursor += length
    return operations


def build_7a_block(address: int, payload: bytes) -> dict:
    if address % PAGE_SIZE:
        raise ValueError("0x7A address must be 256-byte aligned")
    if not payload:
        raise ValueError("0x7A payload must not be empty")
    header = b"\x7A" + address.to_bytes(4, "big") + len(payload).to_bytes(4, "big")
    checksum = xor_chk(header + payload)
    return {
        "address": f"0x{address:08X}",
        "length": len(payload),
        "header_hex": header.hex(" ").upper(),
        "tail_length_including_chk": len(payload) + 1,
        "chk": f"0x{checksum:02X}",
        "payload_sha256": sha256(payload),
    }


def build_plan(image: bytes, block_size: int) -> dict:
    if block_size not in ALLOWED_7A_BLOCKS:
        raise ValueError(f"0x7A block size must be one of {ALLOWED_7A_BLOCKS}")
    if not image:
        raise ValueError("image must not be empty")
    if len(image) > E31_SIZE:
        raise ValueError("image exceeds E31 partition capacity")

    erase_length = round_up(len(image), SECTOR_SIZE)
    erase_end = E31_BASE + erase_length
    if erase_end > E31_END:
        raise ValueError("rounded erase range exceeds E31 partition")

    writes = []
    for offset in range(0, len(image), block_size):
        payload = image[offset:offset + block_size]
        writes.append(build_7a_block(E31_BASE + offset, payload))

    readback_pages = erase_length // PAGE_SIZE
    readback_sha = sha256(image + b"\xFF" * (erase_length - len(image)))
    return {
        "plan": "MS150-ST1000-E31-real-image-0x7A",
        "execution": "PLAN_ONLY_NO_SERIAL_IO",
        "partition": {
            "name": "firmware/E31",
            "start": f"0x{E31_BASE:08X}",
            "size": f"0x{E31_SIZE:08X}",
            "end_exclusive": f"0x{E31_END:08X}",
        },
        "image": {
            "length": len(image),
            "sha256": sha256(image),
            "padded_erase_length": erase_length,
            "erase_end_exclusive": f"0x{erase_end:08X}",
            "readback_expected_sha256_with_ff_padding": readback_sha,
        },
        "erase": build_erase_plan(E31_BASE, len(image)),
        "write": {
            "opcode": "0x7A",
            "block_size": block_size,
            "block_count": len(writes),
            "blocks": writes,
            "protocol": "9-byte header, TX_CPLT, wait 30ms, payload+CHK, exact 0x06 ACK",
        },
        "readback": {
            "opcode": "0xEB",
            "page_size": PAGE_SIZE,
            "start": f"0x{E31_BASE:08X}",
            "end_exclusive": f"0x{erase_end:08X}",
            "page_count": readback_pages,
            "address_step": PAGE_SIZE,
            "response_per_page": "exactly 256 raw bytes; no ACK framing",
        },
    }


def verify_readback(image: bytes, readback: bytes) -> dict:
    erase_length = round_up(len(image), SECTOR_SIZE)
    expected = image + b"\xFF" * (erase_length - len(image))
    if len(readback) != erase_length:
        return {
            "pass": False,
            "reason": "READBACK_LENGTH_MISMATCH",
            "expected_length": erase_length,
            "actual_length": len(readback),
            "expected_sha256": sha256(expected),
            "actual_sha256": sha256(readback),
        }

    mismatches = [i for i, (a, b) in enumerate(zip(expected, readback)) if a != b]
    first = mismatches[0] if mismatches else None
    return {
        "pass": not mismatches,
        "reason": "BYTE_FOR_BYTE_MATCH" if not mismatches else "DATA_MISMATCH",
        "expected_length": len(expected),
        "actual_length": len(readback),
        "mismatch_count": len(mismatches),
        "first_mismatch_offset": None if first is None else f"0x{first:08X}",
        "first_mismatch_address": None if first is None else f"0x{E31_BASE + first:08X}",
        "expected_sha256": sha256(expected),
        "actual_sha256": sha256(readback),
    }


def validate_ca034_image(image: bytes) -> None:
    if len(image) != CA034_E31_LENGTH:
        raise ValueError(
            f"CA034 E31 length mismatch: expected={CA034_E31_LENGTH}, actual={len(image)}"
        )
    actual = sha256(image)
    if actual != CA034_E31_SHA256:
        raise ValueError(
            f"CA034 E31 SHA-256 mismatch: expected={CA034_E31_SHA256}, actual={actual}"
        )


def self_test() -> dict:
    image = bytes((i * 17 + 3) & 0xFF for i in range(4096 + 16384 + 777))
    results = []
    for block_size in ALLOWED_7A_BLOCKS:
        plan = build_plan(image, block_size)
        assert plan["write"]["block_size"] == block_size
        assert all(int(x["address"], 16) % PAGE_SIZE == 0 for x in plan["write"]["blocks"])
        assert all(x["length"] <= block_size for x in plan["write"]["blocks"])
        assert sum(x["length"] for x in plan["write"]["blocks"]) == len(image)
        assert plan["readback"]["page_count"] * PAGE_SIZE == plan["image"]["padded_erase_length"]
        padded = image + b"\xFF" * (plan["image"]["padded_erase_length"] - len(image))
        assert verify_readback(image, padded)["pass"]
        corrupted = bytearray(padded)
        corrupted[123] ^= 0x01
        assert not verify_readback(image, bytes(corrupted))["pass"]
        results.append({
            "block_size": block_size,
            "write_blocks": plan["write"]["block_count"],
            "erase_ops": len(plan["erase"]),
            "readback_pages": plan["readback"]["page_count"],
            "readback_compare": "PASS",
        })

    ca034_erase = build_erase_plan(E31_BASE, CA034_E31_LENGTH)
    counts = {}
    for op in ca034_erase:
        counts[op["opcode"]] = counts.get(op["opcode"], 0) + 1
    assert counts == {"0x20": 21, "0xD8": 37}
    assert E31_BASE + round_up(CA034_E31_LENGTH, SECTOR_SIZE) == 0x0028D000
    return {"self_test": "PASS", "results": results,
            "ca034_erase_ops": counts, "ca034_erase_end": "0x0028D000"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--image", type=Path)
    parser.add_argument("--block-size", type=int, choices=ALLOWED_7A_BLOCKS)
    parser.add_argument("--readback", type=Path,
                        help="raw contiguous EB readback bytes, including FF padding to erase boundary")
    parser.add_argument("--allow-unpinned-image", action="store_true",
                        help="allow non-CA034 E31 image; still enforces E31 partition bounds")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    if args.self_test:
        result = self_test()
    else:
        if args.image is None or args.block_size is None:
            parser.error("--image and --block-size are required unless --self-test is used")
        image = args.image.read_bytes()
        if not args.allow_unpinned_image:
            validate_ca034_image(image)
        result = build_plan(image, args.block_size)
        if args.readback is not None:
            result["readback_verification"] = verify_readback(image, args.readback.read_bytes())

    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
        print(f"Output: {args.output}")
    else:
        print(rendered, end="")
    return 0 if result.get("self_test") == "PASS" or result.get("readback_verification", {}).get("pass", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
