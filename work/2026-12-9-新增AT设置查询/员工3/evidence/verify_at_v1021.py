from datetime import datetime
from pathlib import Path
import time
import serial

PORT = "COM8"
BAUD = 115200
LOG_PATH = Path(__file__).with_name("com8_v1021_raw.log")


def send_at(ser, cmd, log_lines, wait_s=2.0):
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
            if b"\r\nOK\r\n" in buf or b"\r\nERROR\r\n" in buf:
                break
        else:
            time.sleep(0.02)
    text = buf.decode("utf-8", errors="replace").strip()
    entry = f"[{ts}] TX: {cmd}\n[{ts}] RX:\n{text}\n" + ("-" * 60)
    log_lines.append(entry)
    print(entry, flush=True)
    return text


def main():
    log_lines = [f"=== COM8 Serial Verification Log ({datetime.now().isoformat()}) ==="]
    try:
        with serial.Serial(PORT, BAUD, timeout=0.1) as ser:
            time.sleep(1.0)
            ser.write(b"\r\n")
            ser.flush()
            time.sleep(0.5)
            ser.reset_input_buffer()

            # 1. Identity & OTA Build ID
            r_ver = send_at(ser, "AT+MCUVER?", log_lines)
            assert "OK" in r_ver, r_ver
            r_ota = send_at(ser, "AT+MCUOTASTAT?", log_lines)
            assert "860af419048f4ec8a65bf89bcdb3f46e" in r_ota and "OK" in r_ota, r_ota

            # 2. A01 Flash
            r_flash = send_at(ser, "AT+MCUFLASH?", log_lines)
            assert '"sfud_ready":true' in r_flash and '"fal_ready":true' in r_flash, r_flash
            assert '"jedec":"684017"' in r_flash and '"size_bytes":8388608' in r_flash, r_flash
            assert "+MCUERROR:2" in send_at(ser, "AT+MCUFLASH=1", log_lines)

            # 3. A05 Negative cases
            r_pwr0 = send_at(ser, "AT+MCUPWR?", log_lines)
            assert '"bt":1,"gps":1,"ntn":1' in r_pwr0, r_pwr0
            for bad in ["AT+MCUPWR=WIFI,1", "AT+MCUPWR=BT,2", "AT+MCUPWR=BT,00",
                        "AT+MCUPWR=NTN, 0", "AT+MCUPWR=GPS,-0", "AT+MCUPWR=bt,0"]:
                r_bad = send_at(ser, bad, log_lines)
                assert "+MCUERROR:1" in r_bad and "ERROR" in r_bad, f"{bad} -> {r_bad}"
            r_lc = send_at(ser, "at+mcupwr?", log_lines)
            assert "+MCUAPPLY" not in r_lc and "+MCUPWR" not in r_lc, r_lc
            assert '"bt":1,"gps":1,"ntn":1' in send_at(ser, "AT+MCUPWR?", log_lines)

            # 4. A06/A07 GNSS off -> query -> on -> repeat -> configured -> rapid off/on
            assert '"gps":0' in send_at(ser, "AT+MCUPWR=GPS,0", log_lines)
            r_gnss0 = send_at(ser, "AT+MCUGNSS?", log_lines)
            assert '"configured":false' in r_gnss0 and '"valid":false' in r_gnss0, r_gnss0
            assert "+MCUTIME:0," in send_at(ser, "AT+MCUTIME?", log_lines)
            assert '"gps":1' in send_at(ser, "AT+MCUPWR=GPS,1", log_lines)
            assert '"gps":1' in send_at(ser, "AT+MCUPWR=GPS,1", log_lines)
            r_gnss1 = ""
            for _ in range(8):
                time.sleep(1.0)
                r_gnss1 = send_at(ser, "AT+MCUGNSS?", log_lines)
                if '"configured":true' in r_gnss1:
                    break
            assert '"configured":true' in r_gnss1, r_gnss1
            assert '"gps":0' in send_at(ser, "AT+MCUPWR=GPS,0", log_lines)
            assert '"gps":1' in send_at(ser, "AT+MCUPWR=GPS,1", log_lines)

            # 5. A08 Mode 0 NTN off -> passthrough AT -> NTN on
            assert '"ntn":0' in send_at(ser, "AT+MCUPWR=NTN,0", log_lines)
            r_pt = send_at(ser, "AT", log_lines)
            assert "+MCUERROR:5" in r_pt and "ERROR" in r_pt, r_pt
            r_ntn1 = send_at(ser, "AT+MCUPWR=NTN,1", log_lines)
            assert '"ntn":1' in r_ntn1 and "OK" in r_ntn1, r_ntn1

            # 6. A03 Mode 0 BT off/on
            assert '"bt":0' in send_at(ser, "AT+MCUPWR=BT,0", log_lines)
            assert '"bt":1' in send_at(ser, "AT+MCUPWR=BT,1", log_lines)

            # 7. A03 Mode 1 (RAW) maintenance session: all 3 rails
            assert "OK" in send_at(ser, "AT+MCUMODE=1", log_lines)
            time.sleep(1.3)
            ser.write(b"+++")
            ser.flush()
            time.sleep(1.3)
            assert "OK" in send_at(ser, "AT+MCUCFG=1", log_lines)
            assert '"jedec":"684017"' in send_at(ser, "AT+MCUFLASH?", log_lines)
            for mod in ["BT", "GPS", "NTN"]:
                assert f'"{mod.lower()}":0' in send_at(ser, f"AT+MCUPWR={mod},0", log_lines)
                assert f'"{mod.lower()}":0' in send_at(ser, "AT+MCUPWR?", log_lines)
                assert f'"{mod.lower()}":1' in send_at(ser, f"AT+MCUPWR={mod},1", log_lines)
                assert f'"{mod.lower()}":1' in send_at(ser, "AT+MCUPWR?", log_lines)
            assert "OK" in send_at(ser, "AT+MCUCFG=0", log_lines)
            time.sleep(1.3)
            ser.write(b"+++")
            ser.flush()
            time.sleep(1.3)
            assert "OK" in send_at(ser, "AT+MCUCFG=1", log_lines)
            assert "OK" in send_at(ser, "AT+MCUMODE=0", log_lines)

            # 8. A12 Non-persistence across reboot
            assert '"gps":0' in send_at(ser, "AT+MCUPWR=GPS,0", log_lines)
            assert "OK" in send_at(ser, "AT+MCUREBOOT", log_lines)
            time.sleep(3.5)
            assert '"bt":1,"gps":1,"ntn":1' in send_at(ser, "AT+MCUPWR?", log_lines)

            log_lines.append("ALL V1.0.21 SERIAL CHECKS PASSED!")
            print("ALL V1.0.21 SERIAL CHECKS PASSED!")
    finally:
        LOG_PATH.write_text("\n".join(log_lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
