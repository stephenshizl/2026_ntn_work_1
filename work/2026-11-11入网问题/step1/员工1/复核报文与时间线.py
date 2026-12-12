from pathlib import Path
import csv
import hashlib
import ipaddress
import json
import re
import struct

OUT = Path(__file__).resolve().parent
snapshot = next((OUT / '证据快照').glob('*.log'))
raw = snapshot.read_bytes()
lines = raw.split(b'\n')

def checksum(data):
    if len(data) % 2:
        data += b'\0'
    value = sum(struct.unpack(f'!{len(data)//2}H', data))
    while value >> 16:
        value = (value & 65535) + (value >> 16)
    return (~value) & 65535

# 从本次 CP Service Request 的 OTA 原文提取嵌入的 IPv4 报文。
ota = lines[130730 - 1]
assert b'2026-11-11 15:20:22.865' in ota
hex_body = re.search(rb'77,([0-9a-f]+)', ota).group(1)
nas = bytes.fromhex(hex_body.decode())
start = nas.index(bytes.fromhex('45000020'))
length = int.from_bytes(nas[start+2:start+4], 'big')
packet = nas[start:start+length]
ihl = (packet[0] & 15) * 4
icmp = packet[ihl:]
decoded = dict(
    snapshot=str(snapshot), source_line=130730,
    ip_hex=packet.hex(), version=packet[0] >> 4,
    header_bytes=ihl, total_bytes=length, ttl=packet[8], protocol=packet[9],
    source=str(ipaddress.ip_address(packet[12:16])),
    destination=str(ipaddress.ip_address(packet[16:20])),
    icmp_type=icmp[0], icmp_code=icmp[1],
    icmp_id=int.from_bytes(icmp[4:6], 'big'),
    icmp_seq=int.from_bytes(icmp[6:8], 'big'),
    payload_ascii=icmp[8:].decode('ascii'),
    ipv4_checksum_valid=checksum(packet[:ihl]) == 0,
    icmp_checksum_valid=checksum(icmp) == 0,
)
assert decoded['destination'] == '36.33.216.53'
assert decoded['source'] == '100.66.29.102'
assert decoded['total_bytes'] == 32 and len(icmp[8:]) == 4
assert decoded['icmp_type'] == 8 and decoded['icmp_code'] == 0
assert decoded['ipv4_checksum_valid'] and decoded['icmp_checksum_valid']
(OUT / 'ping报文解码.json').write_text(json.dumps(decoded, ensure_ascii=False, indent=2), encoding='utf-8')

selected = [84519,84579,84600,84606,84614,84644,103761,112710,121643,125262,
            130706,130712,130716,130729,130730,130740,130746,130804,
            133556,133843,133844,133845,133850,135242,136727,136740,136746,
            137403,137405,137858,137871,137875,137877,137879,137880,137895,
            138015,138022,138308,139508,139511,139570,142180,142227,
            142241,142242,142243,142244,142245,142246,142247,142248]
with (OUT / '关键时间线.csv').open('w', encoding='utf-8-sig', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['snapshot_line', 'time_if_present', 'raw_text'])
    for number in selected:
        text = lines[number - 1].decode('utf-8', errors='replace').rstrip('\r')
        text = ''.join(c if ord(c) >= 32 else f'\\x{ord(c):02x}' for c in text)
        writer.writerow([number, text[:23] if text.startswith('2026-11-11') else '', text])

measurements = []
for number, line in enumerate(lines, 1):
    if b'2026-11-11 15:20:22.831' <= line[:23] <= b'2026-11-11 15:20:52.831':
        match = re.search(rb'Scell\(CarrierFreq,CellId\),rsrp,rsrq,rssi,snr,diff:([\d,-]+)', line)
        if match:
            measurements.append(dict(line=number, time=line[:23].decode(), values=list(map(int, match[1].split(b',')))))
statistics = dict(snapshot_sha256=hashlib.sha256(raw).hexdigest(),
                  ping_measurement_sample_count=len(measurements),
                  rsrp_raw_min=min(x['values'][2] for x in measurements),
                  rsrp_raw_max=max(x['values'][2] for x in measurements),
                  physical_cell_ids=sorted({x['values'][1] for x in measurements}),
                  measurements=measurements)
(OUT / '测量统计.json').write_text(json.dumps(statistics, ensure_ascii=False, indent=2), encoding='utf-8')
manifest = json.loads((OUT / '输入文件清单.json').read_text(encoding='utf-8'))
entry = next(x for x in manifest['logs'] if x['snapshot'])
assert entry['sha256'] == statistics['snapshot_sha256']
assert entry['bytes'] == len(raw)
print('复核通过：快照 SHA256 一致；IPv4/ICMP 校验和正确；4 字节载荷；关键时间线和测量统计已保存。')
