from pathlib import Path
import re,json,hashlib,datetime
ROOT=Path(r'F:\work-2026\2026-9-9-智联安铱星NTN物联网智能终端')
OUT=Path(__file__).parent
LOGDIR=ROOT/'ms150-升级工具/MCDT_5.4_Deploy_20260702_150214/mlink/log/E31'
SNAP=OUT/'证据快照'; SNAP.mkdir(exist_ok=True)
manifest=[]
for p in sorted(LOGDIR.glob('*.log')):
    snap=SNAP/p.name
    data=snap.read_bytes() if snap.exists() else p.read_bytes()
    lines=data.split(b'\n')
    stamps=re.findall(rb'2026-11-11 \d\d:\d\d:\d\d\.\d{3}',data)
    manifest.append(dict(file=str(p),snapshot=str(snap) if '15_12_18' in p.name else None,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),first_time=stamps[0].decode() if stamps else None,last_time=stamps[-1].decode() if stamps else None,lines=len(lines)))
    if '15_12_18' in p.name:
        snap=SNAP/p.name
        if not snap.exists(): snap.write_bytes(data)
        else: data=snap.read_bytes(); lines=data.split(b'\n')
        def clean(b):
            s=b.decode('utf-8',errors='replace').rstrip('\r')
            return ''.join(c if c=='\t' or ord(c)>=32 else f'\\x{ord(c):02x}' for c in s)
        def write_ranges(name,ranges):
            with (OUT/name).open('w',encoding='utf-8') as f:
                f.write('SOURCE SNAPSHOT: '+str(snap)+'\nLine numbers use LF, matching rg -n. Control bytes escaped; long raw sections kept in snapshot.\n')
                for a,b in ranges:
                    f.write(f'\n===== L{a}-L{b} =====\n')
                    for i in range(a-1,min(b,len(lines))):
                        s=clean(lines[i]); f.write(f'{i+1}: {s[:1800]}'+(' [TRUNCATED; see raw snapshot]' if len(s)>1800 else '')+'\n')
        write_ranges('关键日志上下文.txt',[(84490,84695),(103755,103770),(112705,112720),(121638,121655),(125235,125280),(130680,130890),(133530,133580),(133830,133875),(135230,135250),(136727,136770),(137385,137435),(137850,138075),(138300,138315),(139500,139585),(142170,142250)])
        patterns=[b'MKPING',b'ping',b'icmp',b'IPv4',b'ip4',b'IP4',b'ip addr',b'IP addr',b'pdp',b'CP_DATA',b'DATA_REQ',b'DATA_CNF',b'DATA_CFM',b'SERVICE_REQUEST',b'SERVICE REQ',b'RANDOM_ACCESS',b'RACH',b'RLF',b'RADIO_LINK',b'REJECT',b'FAIL',b'ERROR',b'T300',b'T301',b'T310',b'T319',b'T3417',b'RRC_MST',b'OutOfSync']
        with (OUT/'15时17分后_协议关键事件.txt').open('w',encoding='utf-8') as f:
            t=''
            for i,l in enumerate(lines,1):
                m=re.match(rb'(2026-11-11 \d\d:\d\d:\d\d\.\d{3})',l)
                if m: t=m[1].decode()
                if t>='2026-11-11 15:17:00' and any(x.lower() in l.lower() for x in patterns):
                    s=clean(l);f.write(f'L{i} [nearest timestamp {t}] {s[:1600]}'+(' [TRUNCATED]' if len(s)>1600 else '')+'\n')
    print(p.name,len(data),manifest[-1]['first_time'],manifest[-1]['last_time'])
sources=[]
for p in [OUT.parent/'step1-issue.txt',next((ROOT/'work').glob('MS150*AT*.pdf'))]:
    data=p.read_bytes()
    sources.append(dict(file=str(p),bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
(OUT/'输入文件清单.json').write_text(json.dumps(dict(inventory_generated_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),logs=manifest,sources=sources),ensure_ascii=False,indent=2),encoding='utf-8')
print('Evidence extracted')
