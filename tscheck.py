#!/usr/bin/env python3
"""TS segment checker: compare PAT/PMT, stream types, first PTS and
continuity counters across .ts segments. Usage:
  python3 tscheck.py seg_0005.ts seg_0006.ts
Prints plain text (screenshot-friendly)."""
import sys

def parse_pts(p):
    # p: bytes starting at PES header (00 00 01 xx ...), PTS at offset 9
    if len(p) < 14 or p[0] != 0 or p[1] != 0 or p[2] != 1:
        return None
    pts_dts = (p[7] >> 6) & 3
    if pts_dts not in (2, 3):
        return None
    return ((p[9] >> 1 & 7) << 30) | (p[10] << 22) | \
           ((p[11] >> 1 & 0x7f) << 15) | (p[12] << 7) | (p[13] >> 1 & 0x7f)

def analyze(path):
    data = open(path, 'rb').read()
    print(f"== {path} size={len(data)} ==")
    n = len(data) // 188
    print(f"packets={n} remainder={len(data) % 188}")
    if n == 0 or data[0] != 0x47:
        print("BAD: no 0x47 sync at offset 0")
        return
    pmt_pid = None
    streams = {}
    first_pts = {}
    last_pts = {}
    cc_err = 0
    last_cc = {}
    pat_seen = 0
    pmt_seen = 0
    pes_count = {}
    for i in range(n):
        pkt = data[i * 188:(i + 1) * 188]
        if pkt[0] != 0x47:
            print(f"packet {i}: BAD SYNC, stop")
            break
        pid = ((pkt[1] & 0x1f) << 8) | pkt[2]
        pusi = (pkt[1] >> 6) & 1
        afc = (pkt[3] >> 4) & 3
        cc = pkt[3] & 0x0f
        if pid in last_cc and afc in (1, 3):
            exp = (last_cc[pid] + 1) & 0x0f
            if cc != exp:
                cc_err += 1
                if cc_err <= 3:
                    print(f"packet {i} pid {pid}: CC {last_cc[pid]}->{cc} (expect {exp})")
        if afc in (1, 3):
            last_cc[pid] = cc
        off = 4
        if afc in (2, 3):
            off += 1 + pkt[4]
        if off >= 188:
            continue
        if pid == 0 and pusi:
            pat_seen += 1
            if pat_seen == 1:
                ptr = pkt[off]
                base = off + 1 + ptr
                sec_len = ((pkt[base + 1] & 0x0f) << 8) | pkt[base + 2]
                for j in range(base + 8, base + 3 + sec_len - 4, 4):
                    prog = (pkt[j] << 8) | pkt[j + 1]
                    ppid = ((pkt[j + 2] & 0x1f) << 8) | pkt[j + 3]
                    print(f"PAT: program {prog} -> PMT pid {ppid}")
                    if prog != 0:
                        pmt_pid = ppid
        elif pid == pmt_pid and pusi:
            pmt_seen += 1
            if pmt_seen == 1:
                ptr = pkt[off]
                base = off + 1 + ptr
                sec_len = ((pkt[base + 1] & 0x0f) << 8) | pkt[base + 2]
                pcr_pid = ((pkt[base + 8] & 0x1f) << 8) | pkt[base + 9]
                print(f"PMT: PCR pid {pcr_pid}")
                pil = ((pkt[base + 10] & 0x0f) << 8) | pkt[base + 11]
                j = base + 12 + pil
                end = base + 3 + sec_len - 4
                while j + 5 <= end:
                    stype = pkt[j]
                    epid = ((pkt[j + 1] & 0x1f) << 8) | pkt[j + 2]
                    eil = ((pkt[j + 3] & 0x0f) << 8) | pkt[j + 4]
                    streams[epid] = stype
                    print(f"PMT: stream type 0x{stype:02x} pid {epid}")
                    j += 5 + eil
        elif pid in streams and pusi:
            pes_count[pid] = pes_count.get(pid, 0) + 1
            pts = parse_pts(pkt[off:off + 20])
            if pts is not None:
                if pid not in first_pts:
                    first_pts[pid] = pts
                last_pts[pid] = pts
    print(f"PAT {pat_seen}x PMT {pmt_seen}x CC-errors {cc_err}")
    for pid, st in sorted(streams.items()):
        fp = first_pts.get(pid)
        lp = last_pts.get(pid)
        fstr = f"{fp} ({fp / 90000:.3f}s)" if fp is not None else "none"
        lstr = f"{lp} ({lp / 90000:.3f}s)" if lp is not None else "none"
        print(f"pid {pid} type 0x{st:02x} PES {pes_count.get(pid, 0)} first PTS {fstr} last PTS {lstr}")

for f in sys.argv[1:]:
    analyze(f)
    print()
