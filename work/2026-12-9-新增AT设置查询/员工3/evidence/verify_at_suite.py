import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
import time
import serial


def parse_json_payload(text, prefix):
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(prefix):
            return json.loads(line[len(prefix):])
    raise AssertionError(f"Missing prefix {prefix} in response:\n{text}")


def send_at(ser, cmd, log_lines, wait_s=2.0, expect_final=True):
    ser.reset_input_buffer()
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    ser.write((cmd + "\r").encode("ascii"))
    ser.flush()
    deadline = time.monotonic() + wait_s
    buf = b""
    while time.monotonic() < deadline:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            buf += chunk
            if expect_final and (b"\r\nOK\r\n" in buf or b"\r\nERROR\r\n" in buf):
                break
        else:
            time.sleep(0.02)
    text = buf.decode("utf-8", errors="replace").strip()
    entry = f"[{ts}] TX: {cmd}\n[{ts}] RX:\n{text}\n" + ("-" * 60)
    log_lines.append(entry)
    print(entry, flush=True)
    return text


def enter_maint(ser, log_lines):
    time.sleep(1.3)
    ser.write(b"+++")
    ser.flush()
    time.sleep(1.3)
    r = send_at(ser, "AT+MCUCFG=1", log_lines)
    assert r.endswith("OK") and '"pc_config":true' in r, f"Failed to enter maint: {r}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="COM8")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--build-id", required=True)
    parser.add_argument("--version", default="1.0.22")
    parser.add_argument("--board", default="V30-EVB-SAMPLE-01")
    args = parser.parse_args()

    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = Path(__file__).with_name(f"com8_v{args.version}_{ts_tag}.log")
    log_lines = [
        "=== COM8 R06 Serial Verification Log ===",
        f"Start: {datetime.now().isoformat()}",
        f"Port: {args.port} @ {args.baud} 8N1",
        f"Board: {args.board}",
        f"Expected Version: {args.version}",
        f"Expected Build ID: {args.build_id}",
        "=" * 60,
    ]

    init_mode = None
    ready_for_cleanup = False
    main_passed = False
    cleanup_ok = True
    try:
        ser = serial.Serial(args.port, args.baud, timeout=0.1)
    except Exception as exc:
        err_msg = f"[{datetime.now().isoformat()}] OPEN FAILED on {args.port}: {repr(exc)}"
        log_lines.append(err_msg)
        log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        print(err_msg, file=sys.stderr)
        sys.exit(2)

    try:
        with ser:
            try:
                time.sleep(1.0)
                ser.write(b"\r\n")
                ser.flush()
                time.sleep(0.4)
                ser.reset_input_buffer()

                # Detect whether board starts in Mode 0 or Mode 1 (RAW) before identity query.
                r_ota = send_at(ser, "AT+MCUOTASTAT?", log_lines, wait_s=1.5)
                if "+MCUOTASTAT:" not in r_ota:
                    enter_maint(ser, log_lines)
                    r_ota = send_at(ser, "AT+MCUOTASTAT?", log_lines)
                assert r_ota.endswith("OK"), r_ota
                ota_json = parse_json_payload(r_ota, "+MCUOTASTAT:")
                assert ota_json.get("build") == args.build_id, ota_json
                assert ota_json.get("confirmed") is True, ota_json

                r_ver = send_at(ser, "AT+MCUVER?", log_lines)
                assert r_ver.endswith("OK"), r_ver

                r_upg = send_at(ser, "AT+MCUUPG?", log_lines)
                assert r_upg.endswith("OK") and "+MCUUPG:" in r_upg, r_upg

                r_mode = send_at(ser, "AT+MCUMODE?", log_lines)
                init_mode = parse_json_payload(r_mode, "+MCUMODE:").get("effective", 0)

                r_pwr0 = send_at(ser, "AT+MCUPWR?", log_lines)
                pwr0 = parse_json_payload(r_pwr0, "+MCUPWR:")
                assert (pwr0["bt"], pwr0["gps"], pwr0["ntn"]) == (1, 1, 1), pwr0
                ready_for_cleanup = True

                if init_mode != 0:
                    assert send_at(ser, "AT+MCUMODE=0", log_lines).endswith("OK")

                # A01 Flash
                r_flash = send_at(ser, "AT+MCUFLASH?", log_lines)
                fl = parse_json_payload(r_flash, "+MCUFLASH:")
                assert fl["sfud_ready"] is True and fl["fal_ready"] is True, fl
                assert fl["jedec"] == "684017" and fl["size_bytes"] == 8388608, fl
                r_fl_err = send_at(ser, "AT+MCUFLASH=1", log_lines)
                assert "+MCUERROR:2" in r_fl_err and r_fl_err.endswith("ERROR"), r_fl_err

                # A05 Negative & Case-sensitivity
                for bad in ["AT+MCUPWR=WIFI,1", "AT+MCUPWR=BT,2", "AT+MCUPWR=BT,00",
                            "AT+MCUPWR=NTN, 0", "AT+MCUPWR=GPS,-0", "AT+MCUPWR=bt,0"]:
                    r_bad = send_at(ser, bad, log_lines)
                    assert "+MCUERROR:1" in r_bad and r_bad.endswith("ERROR"), f"{bad} -> {r_bad}"
                r_lc = send_at(ser, "at+mcupwr?", log_lines)
                assert "+MCUAPPLY" not in r_lc and "+MCUPWR" not in r_lc, r_lc
                assert parse_json_payload(send_at(ser, "AT+MCUPWR?", log_lines), "+MCUPWR:") == pwr0

                # A06/A07 GNSS off -> query -> on -> repeat -> configured -> rapid off/on -> configured
                assert '"gps":0' in send_at(ser, "AT+MCUPWR=GPS,0", log_lines)
                r_gnss0 = send_at(ser, "AT+MCUGNSS?", log_lines)
                g0 = parse_json_payload(r_gnss0, "+MCUGNSS:")
                assert g0["configured"] is False and g0["valid"] is False, g0
                assert "+MCUTIME:0," in send_at(ser, "AT+MCUTIME?", log_lines)
                assert '"gps":1' in send_at(ser, "AT+MCUPWR=GPS,1", log_lines)
                assert '"gps":1' in send_at(ser, "AT+MCUPWR=GPS,1", log_lines)
                g1 = {}
                for _ in range(8):
                    time.sleep(1.0)
                    g1 = parse_json_payload(send_at(ser, "AT+MCUGNSS?", log_lines), "+MCUGNSS:")
                    if g1.get("configured") is True:
                        break
                assert g1.get("configured") is True, g1
                assert '"gps":0' in send_at(ser, "AT+MCUPWR=GPS,0", log_lines)
                assert '"gps":1' in send_at(ser, "AT+MCUPWR=GPS,1", log_lines)
                g2 = {}
                for _ in range(8):
                    time.sleep(1.0)
                    g2 = parse_json_payload(send_at(ser, "AT+MCUGNSS?", log_lines), "+MCUGNSS:")
                    if g2.get("configured") is True:
                        break
                assert g2.get("configured") is True, g2

                # A08 Mode 0 NTN off -> passthrough AT -> NTN on -> passthrough AT recovery
                assert '"ntn":0' in send_at(ser, "AT+MCUPWR=NTN,0", log_lines)
                r_pt = send_at(ser, "AT", log_lines)
                assert "+MCUERROR:5" in r_pt and r_pt.endswith("ERROR"), r_pt
                assert '"ntn":1' in send_at(ser, "AT+MCUPWR=NTN,1", log_lines)
                r_at_ok = ""
                for _ in range(6):
                    time.sleep(1.0)
                    r_at_ok = send_at(ser, "AT", log_lines, wait_s=2.0)
                    if "OK" in r_at_ok and "+MCUERROR" not in r_at_ok:
                        break
                assert "OK" in r_at_ok and "+MCUERROR" not in r_at_ok, f"NTN passthrough AT did not recover: {r_at_ok}"

                # A03 Mode 0 BT off/on
                assert '"bt":0' in send_at(ser, "AT+MCUPWR=BT,0", log_lines)
                assert parse_json_payload(send_at(ser, "AT+MCUPWR?", log_lines), "+MCUPWR:")["bt"] == 0
                assert '"bt":1' in send_at(ser, "AT+MCUPWR=BT,1", log_lines)
                assert parse_json_payload(send_at(ser, "AT+MCUPWR?", log_lines), "+MCUPWR:")["bt"] == 1

                # A03 Mode 1 (RAW) maintenance session: all 3 rails
                assert send_at(ser, "AT+MCUMODE=1", log_lines).endswith("OK")
                enter_maint(ser, log_lines)
                assert '"jedec":"684017"' in send_at(ser, "AT+MCUFLASH?", log_lines)
                for mod in ["BT", "GPS", "NTN"]:
                    assert f'"{mod.lower()}":0' in send_at(ser, f"AT+MCUPWR={mod},0", log_lines)
                    assert parse_json_payload(send_at(ser, "AT+MCUPWR?", log_lines), "+MCUPWR:")[mod.lower()] == 0
                    assert f'"{mod.lower()}":1' in send_at(ser, f"AT+MCUPWR={mod},1", log_lines)
                    assert parse_json_payload(send_at(ser, "AT+MCUPWR?", log_lines), "+MCUPWR:")[mod.lower()] == 1
                assert send_at(ser, "AT+MCUCFG=0", log_lines).endswith("OK")
                enter_maint(ser, log_lines)
                assert send_at(ser, "AT+MCUMODE=0", log_lines).endswith("OK")

                # A12 Non-persistence across reboot + post-reboot Build ID check
                assert '"gps":0' in send_at(ser, "AT+MCUPWR=GPS,0", log_lines)
                assert send_at(ser, "AT+MCUREBOOT", log_lines).endswith("OK")
                time.sleep(3.5)
                post_pwr = parse_json_payload(send_at(ser, "AT+MCUPWR?", log_lines), "+MCUPWR:")
                assert (post_pwr["bt"], post_pwr["gps"], post_pwr["ntn"]) == (1, 1, 1), post_pwr
                post_ota = parse_json_payload(send_at(ser, "AT+MCUOTASTAT?", log_lines), "+MCUOTASTAT:")
                assert post_ota.get("build") == args.build_id and post_ota.get("confirmed") is True, post_ota

                main_passed = True
            except Exception as exc:
                err_msg = f"[{datetime.now().isoformat()}] [TEST FAILED] {repr(exc)}"
                log_lines.append(err_msg)
                print(err_msg, file=sys.stderr)
                raise
            finally:
                # Only send restore writes after firmware identity & initial state are verified.
                if not ready_for_cleanup:
                    log_lines.append("[CLEANUP SKIPPED] Firmware identity or initial state not verified; no restore writes sent.")
                else:
                    try:
                        cur = send_at(ser, "AT+MCUMODE?", log_lines, wait_s=1.0)
                        if "+MCUMODE:" not in cur:
                            enter_maint(ser, log_lines)
                        for mod in ["BT", "GPS", "NTN"]:
                            r_set = send_at(ser, f"AT+MCUPWR={mod},1", log_lines, wait_s=1.0)
                            assert r_set.endswith("OK") and "+MCUAPPLY:" in r_set, f"Restore {mod},1 failed: {r_set}"
                        restored_pwr = send_at(ser, "AT+MCUPWR?", log_lines, wait_s=1.0)
                        rp = parse_json_payload(restored_pwr, "+MCUPWR:")
                        assert (rp["bt"], rp["gps"], rp["ntn"]) == (1, 1, 1), f"Restored power mismatch: {rp}"
                        r_sm = send_at(ser, f"AT+MCUMODE={init_mode}", log_lines, wait_s=1.0)
                        assert r_sm.endswith("OK") and "+MCUAPPLY:" in r_sm, f"Restore mode={init_mode} failed: {r_sm}"
                        rm = parse_json_payload(send_at(ser, "AT+MCUMODE?", log_lines, wait_s=1.0), "+MCUMODE:")
                        assert rm.get("effective") == init_mode, f"Restored mode mismatch: {rm}"
                        if init_mode == 1:
                            r_exit = send_at(ser, "AT+MCUCFG=0", log_lines, wait_s=1.0)
                            assert r_exit.endswith("OK"), f"Exit maint failed: {r_exit}"
                        log_lines.append(f"[CLEANUP VERIFIED] bt={rp['bt']}, gps={rp['gps']}, ntn={rp['ntn']}, mode={rm.get('effective')}")
                    except Exception as cleanup_exc:
                        cleanup_ok = False
                        log_lines.append(f"[CLEANUP FAILED] {repr(cleanup_exc)}")
    finally:
        if main_passed and cleanup_ok:
            log_lines.append("ALL R06 COM8 BASIC SERIAL CHECKS PASSED!")
            print("ALL R06 COM8 BASIC SERIAL CHECKS PASSED!")
        log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        print(f"Saved log: {log_path}")
        if main_passed and not cleanup_ok:
            sys.exit(1)


if __name__ == "__main__":
    main()
