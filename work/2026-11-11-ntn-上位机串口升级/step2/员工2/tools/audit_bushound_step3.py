
# -*- coding: utf-8 -*-
"""Strict Step2/Step3 Bus Hound audit for MS150/ST1000.

This is Employee 2's independent audit runner. It deliberately does not modify
Employee 3's frozen protocol parser or NV compiler.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

STEP2_DIR = Path(__file__).resolve().parents[2]
EMPLOYEE3_TOOLS = STEP2_DIR / "员工3" / "tools"
sys.path.insert(0, str(EMPLOYEE3_TOOLS))
try:
    from compile_nv_xml_v2 import compile_nv_xml
except Exception:  # NV compile check can be disabled for parser-only tests
    compile_nv_xml = None

OUT_JSON = Path(__file__).resolve().parent / "audit_result_step3.json"
HEX_PAIR_RE = re.compile(r"^[0-9a-fA-F]{2}$")
CMD_POS_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:\((\d+)\))?")

TARGETS = [
    ("e31", "e31下载.txt", "下载固件/ST1000_V00_R005_CA034/E31/SHARK-NTN_E31_CHIP_ST1000_V00-R005-CA034_20261104111216/SHARK-NTN_E31_CHIP_ST1000_V00-R005-CA034_20261104111216.bin"),
    ("dsp", "dsp下载.txt", "下载固件/ST1000_V00_R005_CA034/DSP/SHARK-NTN_DSP_CHIP_ST1000_V00-R005-CA034_20261104111608.bin"),
    ("nv", "nv下载.txt", "下载固件/ST1000_V00_R005_CA034/shark_ntn_config_nv_v1.9.xml"),
    ("sec_boot", "二级boot下载.txt", "下载固件/ST1000_V00_R005_CA034/shark_ntn_second_boot_v1.3.bin"),
]

C0_TX = bytes.fromhex("C0 3F")
C0_RX = bytes.fromhex("05 00")
REG_TX_1 = bytes.fromhex("57 56 80 00 18 06 00 00 01 61")
REG_TX_2 = bytes.fromhex("57 56 80 00 24 00 00 02 00 58")
REG_RX_1 = b"\r\n56800018 <== 06000001\xF9"
REG_RX_2 = b"\r\n56800024 <== 00000200\xF9"
EXPECTED_REG_COUNTS = {"e31": 2, "dsp": 2, "nv": 4, "sec_boot": 2}
ACK_OPS = {0x46, 0x55, 0x50, 0x20, 0xD8, 0x79, 0x7A, 0x02, 0x32}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def xor_chk(data: bytes, init: int = 0xFF) -> int:
    value = init
    for byte in data:
        value ^= byte
    return value


def add_assertion(items: list, name: str, ok: bool, detail: str = "") -> None:
    items.append({"name": name, "pass": bool(ok), "detail": detail})


def parse_bushound(path: Path) -> dict:
    raw = path.read_bytes()
    lines = raw.splitlines()
    sep_idx = None
    data_start = data_end = pos_start = 0
    for i, raw_line in enumerate(lines[:40]):
        line = raw_line.decode("latin1")
        if line.startswith("------"):
            sep_idx = i
            spans = [m.span() for m in re.finditer(r"-+", line)]
            if len(spans) < 5:
                raise RuntimeError(f"Invalid Bus Hound header columns: {path}")
            data_start, data_end = spans[2]
            pos_start = spans[4][0]
            break
    if sep_idx is None:
        raise RuntimeError(f"Bus Hound table separator not found: {path}")

    events, repeats, warnings = [], [], []
    current = None
    for line_no in range(sep_idx + 1, len(lines)):
        line = lines[line_no].decode("latin1")
        if not line.strip():
            continue
        dev = line[:6].strip()
        phase = line[6:15].strip()
        data_field = line[data_start:data_end]
        pos_field = line[pos_start:].strip() if len(line) > pos_start else ""
        chunk = bytearray()
        for token in data_field.strip().split():
            if len(token) == 2 and HEX_PAIR_RE.match(token):
                chunk.append(int(token, 16))
            else:
                warnings.append({"line": line_no + 1, "token": token})
        match = CMD_POS_RE.search(pos_field)
        cmd_id = int(match.group(1)) if match else -1
        repeat = int(match.group(4)) if match and match.group(4) else 1
        if dev:
            if current is not None:
                events.append(current)
            current = {"dev": dev, "phase": phase, "cmd_id": cmd_id,
                       "rep": repeat, "data": bytearray(chunk),
                       "line_start": line_no + 1, "line_end": line_no + 1}
            if repeat > 1:
                repeats.append({"cmd_id": cmd_id, "phase": phase, "rep": repeat,
                                "line": line_no + 1, "hex": bytes(chunk).hex(" ")})
        elif current is not None:
            current["data"].extend(chunk)
            current["line_end"] = line_no + 1
    if current is not None:
        events.append(current)
    return {"file": path.name, "size": len(raw), "sha256": sha256(raw),
            "lines": len(lines), "events": events, "repeats": repeats,
            "warnings": warnings}


def make_turns(events: list) -> list:
    turns = []
    for event in events:
        if turns and turns[-1]["phase"] == event["phase"] and turns[-1]["dev"] == event["dev"]:
            turns[-1]["chunks"].append(len(event["data"]))
            turns[-1]["data"].extend(event["data"])
            turns[-1]["line_end"] = event["line_end"]
        else:
            turns.append({"dev": event["dev"], "phase": event["phase"],
                          "data": bytearray(event["data"]),
                          "chunks": [len(event["data"])],
                          "line_start": event["line_start"],
                          "line_end": event["line_end"]})
    return turns


def audit_capture(key: str, capture_path: Path, target_path: Path | None,
                  run_nv_compile: bool = True) -> dict:
    parsed = parse_bushound(capture_path)
    turns = make_turns(parsed["events"])
    assertions = []
    commands = []
    reg_writes = []
    c0_responses = []
    eb_reads = []
    write_blocks = []
    write_pages = {}
    table_before = None
    table_after = None
    chk_errors = []
    unsolicited = []
    command_counts = {}

    i = 0
    while i < len(turns):
        turn = turns[i]
        data = bytes(turn["data"])
        if turn["phase"] == "IN":
            unsolicited.append({"len": len(data), "head_hex": data[:16].hex(" "),
                                 "line_start": turn["line_start"]})
            i += 1
            continue
        if turn["phase"] != "OUT" or not data:
            i += 1
            continue
        response = b""
        response_turn = None
        if i + 1 < len(turns) and turns[i + 1]["phase"] == "IN":
            response_turn = turns[i + 1]
            response = bytes(response_turn["data"])
            i += 2
        else:
            i += 1
        op = data[0]
        command = {"op": f"0x{op:02X}", "tx_len": len(data),
                   "tx_hex_head": data[:12].hex(" "),
                   "rx_len": len(response), "rx_hex": response.hex(" "),
                   "line_start": turn["line_start"],
                   "chunks": turn["chunks"]}
        commands.append(command)
        command_counts[f"0x{op:02X}"] = command_counts.get(f"0x{op:02X}", 0) + 1

        if len(data) >= 2 and xor_chk(data[:-1]) != data[-1]:
            chk_errors.append({"op": f"0x{op:02X}", "line": turn["line_start"],
                               "expected": f"0x{xor_chk(data[:-1]):02X}",
                               "actual": f"0x{data[-1]:02X}"})

        if op == 0xC0:
            c0_responses.append({"tx": data, "rx": response})
            add_assertion(assertions, "C0 TX exactly C0 3F", data == C0_TX, data.hex(" "))
            add_assertion(assertions, "C0 RX exactly 05 00", response == C0_RX,
                          f"actual={response.hex(' ')}")
        elif op == 0x57:
            expected = {REG_TX_1: REG_RX_1, REG_TX_2: REG_RX_2}
            expected_rx = expected.get(data)
            reg_writes.append({"tx": data, "rx": response,
                               "line": turn["line_start"],
                               "rx_len": len(response),
                               "rx_ascii": response[:23].decode("latin1", errors="replace")})
            add_assertion(assertions, "0x57 TX is one of frozen register writes",
                          expected_rx is not None, data.hex(" "))
            if expected_rx is not None:
                add_assertion(assertions, "0x57 response exact 24B and exact text/F9",
                              response == expected_rx,
                              f"tx={data.hex(' ')} rx_len={len(response)} rx={response.hex(' ')}")
        elif op in ACK_OPS:
            add_assertion(assertions, f"0x{op:02X} ACK exactly 06",
                          response == b"\x06", f"actual={response.hex(' ')}")
            if op == 0x79:
                valid = len(data) == 5 + 65536 + 1
                add_assertion(assertions, "0x79 frame length 65542 and 5B header chunk",
                              valid and turn["chunks"][0] == 5,
                              f"len={len(data)} chunks={turn['chunks'][:4]}")
                if valid:
                    addr = int.from_bytes(data[1:5], "big")
                    payload = data[5:-1]
                    write_blocks.append({"op": "0x79", "addr": addr,
                                          "length": len(payload), "data": payload,
                                          "first_chunk": turn["chunks"][0]})
            elif op == 0x7A:
                valid_header = len(data) >= 10 and turn["chunks"][0] == 9
                if valid_header:
                    addr = int.from_bytes(data[1:5], "big")
                    declared_len = int.from_bytes(data[5:9], "big")
                    payload = data[9:-1]
                    valid_len = declared_len == len(payload) and declared_len > 0
                    aligned = (addr % 256) == 0
                    add_assertion(assertions, "0x7A header exactly 9B first transfer",
                                  True, f"chunks={turn['chunks'][:5]}")
                    add_assertion(assertions, "0x7A BE32 length equals payload length",
                                  valid_len, f"declared={declared_len} actual={len(payload)}")
                    add_assertion(assertions, "0x7A address 256B aligned", aligned,
                                  f"addr=0x{addr:08X}")
                    write_blocks.append({"op": "0x7A", "addr": addr,
                                          "length": len(payload), "data": payload,
                                          "first_chunk": turn["chunks"][0]})
                else:
                    add_assertion(assertions, "0x7A has complete 9B header", False,
                                  f"len={len(data)} chunks={turn['chunks']}")
            elif op in (0x02, 0x32):
                valid = len(data) == 262
                add_assertion(assertions, f"0x{op:02X} frame exactly 262B", valid,
                              f"len={len(data)}")
                if valid:
                    addr = int.from_bytes(data[1:5], "big")
                    payload = data[5:-1]
                    write_pages[addr] = payload
                    if op == 0x32 and addr == 0:
                        table_after = payload
            elif op in (0x20, 0xD8):
                valid = len(data) == 6
                add_assertion(assertions, f"0x{op:02X} erase command exactly 6B", valid,
                              f"len={len(data)}")
        elif op == 0xEB:
            valid = len(data) == 6 and len(response) == 256
            add_assertion(assertions, "0xEB response is exactly 256 raw bytes", valid,
                          f"addr={int.from_bytes(data[1:5], 'big') if len(data)>=5 else -1:#x} rx={len(response)}")
            if len(data) == 6:
                addr = int.from_bytes(data[1:5], "big")
                eb_reads.append({"addr": addr, "length": len(response),
                                 "sha256": sha256(response), "data": response})
                if addr == 0 and len(response) == 256:
                    table_before = response
        else:
            # Unknown opcodes are retained for review, not silently accepted as known commands.
            command["unknown"] = True

    add_assertion(assertions, "exactly one C0 transaction", len(c0_responses) == 1,
                  f"count={len(c0_responses)}")
    expected_reg_count = EXPECTED_REG_COUNTS[key]
    add_assertion(assertions, "all 0x57 transactions present", len(reg_writes) == expected_reg_count,
                  f"expected={expected_reg_count} actual={len(reg_writes)}")
    expected_reg_sequence = [REG_TX_1, REG_TX_2] * (expected_reg_count // 2)
    actual_reg_sequence = [x["tx"] for x in reg_writes]
    add_assertion(assertions, "0x57 register writes in expected order",
                  actual_reg_sequence == expected_reg_sequence,
                  "actual=" + " | ".join(x.hex(" ") for x in actual_reg_sequence))
    add_assertion(assertions, "all protocol XOR checks pass", len(chk_errors) == 0,
                  f"errors={len(chk_errors)}")
    add_assertion(assertions, "Bus Hound parser has no token warnings", len(parsed["warnings"]) == 0,
                  f"warnings={len(parsed['warnings'])}")

    # Check protocol phase ordering without rejecting the documented redundant
    # second 0x57 pair in the NV capture.
    op_sequence = [int(x["op"], 16) for x in commands]
    def first_index(op):
        return next((i for i, value in enumerate(op_sequence) if value == op), None)
    c0_i, init_i, reg_i, baud_i = (first_index(x) for x in (0xC0, 0x46, 0x57, 0x50))
    add_assertion(assertions, "C0 precedes QSPI init",
                  c0_i is not None and init_i is not None and c0_i < init_i,
                  f"C0={c0_i} 46={init_i}")
    add_assertion(assertions, "QSPI init precedes first 0x57 unlock",
                  init_i is not None and reg_i is not None and init_i < reg_i,
                  f"46={init_i} 57={reg_i}")
    first_two_reg = [i for i, value in enumerate(op_sequence) if value == 0x57][:2]
    add_assertion(assertions, "initial 0x57 unlock pair precedes first baud switch",
                  len(first_two_reg) == 2 and baud_i is not None and first_two_reg[-1] < baud_i,
                  f"57_indices={first_two_reg} first_50={baud_i}")
    baud_indices = [i for i, value in enumerate(op_sequence) if value == 0x50]
    clock_indices = [i for i, value in enumerate(op_sequence) if value == 0x55]
    clocks_before_each_baud = all(any(clock_i < speed_i for clock_i in clock_indices)
                                  for speed_i in baud_indices)
    add_assertion(assertions, "each baud switch has a preceding 0x55 clock setup",
                  bool(baud_indices) and clocks_before_each_baud,
                  f"55={clock_indices} 50={baud_indices}")
    first_erase = next((i for i, value in enumerate(op_sequence) if value in (0x20, 0xD8)), None)
    first_write = next((i for i, value in enumerate(op_sequence) if value in (0x79, 0x7A, 0x02)), None)
    add_assertion(assertions, "erase phase precedes first payload write",
                  first_erase is not None and first_write is not None and first_erase < first_write,
                  f"erase={first_erase} write={first_write}")
    eb_i, table_i = first_index(0xEB), first_index(0x32)
    add_assertion(assertions, "partition-table readback precedes 0x32 table commit",
                  eb_i is not None and table_i is not None and eb_i < table_i,
                  f"EB={eb_i} 32={table_i}")

    # 0xEB in the original Step2 captures is expected to be address 0 only.
    eb_nonzero = [x for x in eb_reads if x["addr"] != 0]
    captured_7a_lengths = [x["length"] for x in write_blocks if x["op"] == "0x7A"]
    write_ranges = sorted((x["addr"], x["addr"] + x["length"], x["op"]) for x in write_blocks)
    overlaps = []
    for previous, current in zip(write_ranges, write_ranges[1:]):
        if current[0] < previous[1]:
            overlaps.append({"previous": previous[:2], "current": current[:2]})
    add_assertion(assertions, "write blocks do not overlap", not overlaps,
                  f"overlaps={overlaps}")

    table_audit = {}
    if table_before is not None and table_after is not None:
        diffs = [i for i, (a, b) in enumerate(zip(table_before, table_after)) if a != b]
        allowed = set(range(0xE8, 0xEC))
        add_assertion(assertions, "partition table changes stamp only",
                      all(i in allowed for i in diffs),
                      f"changed_offsets={[hex(i) for i in diffs]}")
        table_audit = {"before_sha256": sha256(table_before),
                       "after_sha256": sha256(table_after),
                       "changed_offsets": [f"0x{i:02X}" for i in diffs],
                       "stamp_before_le": f"0x{int.from_bytes(table_before[0xE8:0xEC], 'little'):08X}",
                       "stamp_after_le": f"0x{int.from_bytes(table_after[0xE8:0xEC], 'little'):08X}"}

    payload_verify = None
    if target_path is not None and target_path.exists():
        target = target_path.read_bytes()
        if key != "nv":
            ranges = sorted(write_blocks, key=lambda x: x["addr"])
            assembled = bytearray()
            contiguous = bool(ranges)
            cursor = ranges[0]["addr"] if ranges else 0
            for block in ranges:
                if block["addr"] != cursor:
                    contiguous = False
                assembled.extend(block["data"])
                cursor = block["addr"] + block["length"]
            payload_verify = {"wire_len": len(assembled), "target_len": len(target),
                              "contiguous": contiguous, "exact_byte_match": bytes(assembled) == target,
                              "wire_sha256": sha256(bytes(assembled)),
                              "target_sha256": sha256(target)}
            add_assertion(assertions, "TX payload matches target file byte-for-byte",
                          contiguous and bytes(assembled) == target,
                          f"wire={len(assembled)} target={len(target)}")
        elif run_nv_compile and compile_nv_xml is not None:
            nv = compile_nv_xml(target_path, mode="mcdt_compat")
            primary = write_pages.get(0x004C4000, b"") + write_pages.get(0x004C4100, b"")
            backup = write_pages.get(0x004C6000, b"") + write_pages.get(0x004C6100, b"")
            expected = nv["padded_bytes"]
            payload_verify = {"primary_len": len(primary), "backup_len": len(backup),
                              "primary_equals_backup": primary == backup,
                              "exact_match_with_nv_compiler": primary == backup == expected,
                              "wire_sha256": sha256(primary),
                              "compiler_sha256": nv["padded_sha256"]}
            add_assertion(assertions, "NV main/backup match 512B compiler golden",
                          primary == backup == expected,
                          f"primary={len(primary)} backup={len(backup)} expected={len(expected)}")

    passed = all(x["pass"] for x in assertions)
    return {
        "capture_file": parsed["file"], "capture_size": parsed["size"],
        "capture_sha256": parsed["sha256"], "capture_lines": parsed["lines"],
        "capture_events": len(parsed["events"]), "repeat_events": parsed["repeats"],
        "command_counts": command_counts, "c0_count": len(c0_responses),
        "c0_rx": [x["rx"].hex(" ") for x in c0_responses],
        "reg_writes_count": len(reg_writes),
        "reg_writes": [{"tx": x["tx"].hex(" "), "rx_len": x["rx_len"],
                         "rx": x["rx"].hex(" "), "ascii": x["rx_ascii"]} for x in reg_writes],
        "eb_reads": [{"addr": f"0x{x['addr']:08X}", "length": x["length"],
                      "sha256": x["sha256"]} for x in eb_reads],
        "eb_nonzero_read_seen": bool(eb_nonzero),
        "captured_7a_lengths": captured_7a_lengths,
        "captured_7a_4k_seen": 4096 in captured_7a_lengths,
        "captured_7a_16k_seen": 16384 in captured_7a_lengths,
        "write_block_ranges": [{"start": f"0x{s:08X}", "end": f"0x{e:08X}", "op": op}
                               for s, e, op in write_ranges],
        "write_overlaps": overlaps, "table_audit": table_audit,
        "payload_verify": payload_verify, "checksum_errors": chk_errors,
        "assertions": assertions, "capture_audit_passed": passed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step2-dir", type=Path, default=STEP2_DIR)
    parser.add_argument("--output", type=Path, default=OUT_JSON)
    parser.add_argument("--skip-nv-compile", action="store_true")
    args = parser.parse_args()
    if not args.skip_nv_compile and compile_nv_xml is None:
        raise RuntimeError(
            "NV compiler import failed. Keep step2/员工3/tools/compile_nv_xml_v2.py "
            "in the repository, or explicitly pass --skip-nv-compile for parser-only audit."
        )
    step2_dir = args.step2_dir.resolve()
    report = {"audit_date": dt.datetime.now().strftime("%Y-%m-%d"),
              "author": "员工2", "protocol_baseline": "员工3 Step2 V2.0",
              "captures": {}, "capture_audit_passed": False,
              "hardware_gates": {
                  "eb_nonzero_address_read": "NOT_TESTED_ON_TARGET",
                  "flash_write_readback": "NOT_TESTED_ON_TARGET",
                  "uart3_board_internal_1p5m": "NOT_TESTED_ON_TARGET",
                  "7a_4k_16k_target_write": "NOT_TESTED_ON_TARGET",
                  "30ms_and_50_ack_phase": "NOT_TESTED_WITH_LOGIC_ANALYZER"}}
    all_pass = True
    for key, capture_name, target_rel in TARGETS:
        capture = step2_dir / capture_name
        target = step2_dir / target_rel
        if not capture.exists():
            raise FileNotFoundError(capture)
        if not target.exists():
            raise FileNotFoundError(f"Target firmware/source file missing: {target}")
        result = audit_capture(key, capture, target,
                               run_nv_compile=not args.skip_nv_compile)
        report["captures"][key] = result
        all_pass = all_pass and result["capture_audit_passed"]
    report["capture_audit_passed"] = all_pass
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Audit JSON: {args.output}")
    for key, value in report["captures"].items():
        failed = [x for x in value["assertions"] if not x["pass"]]
        print(f"{key}: {'PASS' if value['capture_audit_passed'] else 'FAIL'}; assertions={len(value['assertions'])}; failed={len(failed)}")
        for item in failed:
            print(f"  - {item['name']}: {item['detail']}")
    print("Capture audit:", "PASS" if all_pass else "FAIL")
    print("Hardware gates remain NOT TESTED until target-board evidence is added.")
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())

