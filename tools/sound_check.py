#!/usr/bin/env python3
"""Walk every sound stream from its label and check the walk against the CDL.

    python3 tools/sound_check.py [--rom path/to/tmnt3.nes]

The streams are the labels sfx_NN_channel and song_NN_channel in banks $0F
and $1A-$1D (book: Sound driver). Each is read with the rules of the
driver's two parsers (read_stream, read_sfx_stream_at_y), following calls,
gotos and loops. The script reports how many bytes the walk reaches, the
bytes that the driver read in the emulator traces (cdl/tmnt3.cdl, plane B
INDDATA) but the walk did not reach (there should be none), the bytes two
streams disagree about, and what no stream reaches. Needs the ROM (or the
matching build in build/tmnt3.nes) and ca65/ld65 for the label addresses.
"""
import os
import sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tools.emu.cdl import Cdl
from tools import label_data

def rom_bytes():
    if "--rom" in sys.argv:
        return open(sys.argv[sys.argv.index("--rom") + 1], "rb").read()[16:]
    for p in (os.path.join(ROOT, "build", "tmnt3.nes"), os.path.join(ROOT, "rom", "tmnt3.nes")):
        if os.path.exists(p):
            return open(p, "rb").read()[16:]
    raise SystemExit("no ROM: build it (make) or pass --rom")

rom = rom_bytes()
def off(b,a): return b*0x2000+(a&0x1FFF)
def rdb(b,a): return rom[off(b,a)]
def bank_for(b,a): return 0x1A if a<0xC000 else b
CH=['sq1','sq2','tri','drums','sfxsq','noise']
cover={}  # off -> kind ('tok','arg')
errors=[]
def mark(b,a,kind):
    o=off(bank_for(b,a),a)
    if o in cover and cover[o]!=kind and not (cover[o]=='tok' and kind=='tok'):
        errors.append(('conflict',hex(o),cover[o],kind))
    cover.setdefault(o,kind)
def walk(b,a,ch,sfx):
    seen=set(); stack=[(a,sfx,False)]
    work=[(a,sfx)]
    visited=set()
    while work:
        a,fx=work.pop()
        calls=[]
        held=False
        steps=0
        while True:
            steps+=1
            if steps>5000: errors.append(('runaway',hex(a))); break
            key=(a,fx)
            if key in visited: break
            visited.add(key)
            bb=rdb(bank_for(b,a),a)
            def arg(n):
                for k in range(1,n+1): mark(b,a+k,'arg')
            mark(b,a,'tok')
            if bb>=0xFB:
                if bb==0xFD:
                    arg(2); t=rdb(bank_for(b,a+1),a+1)|rdb(bank_for(b,a+2),a+2)<<8
                    work.append((t,fx)); a+=3; continue  # call returns
                if bb==0xFE:
                    n=rdb(bank_for(b,a+1),a+1)
                    if n==0xFF:
                        arg(3); t=rdb(bank_for(b,a+2),a+2)|rdb(bank_for(b,a+3),a+3)<<8
                        a=t; continue
                    arg(1); a+=2; continue
                if bb==0xFF: break
                a+=1; continue
            if not fx:
                if 0xF0<=bb<=0xFA: a+=1; continue
                if 0xE0<=bb<=0xEF:
                    c=bb-0xE0
                    if c==0:
                        n=1 if ch==3 else (2 if ch==2 else 4)
                        arg(n); a+=1+n; continue
                    if c==7 or c in (0xB,0xC):
                        if rdb(bank_for(b,a+1),a+1)==0: arg(1); a+=2; continue
                        n=2 if c==7 else 3; arg(n); a+=1+n; continue
                    arg(1); a+=2; continue
                if bb==0xDF and ch!=3: fx=True; a+=1; continue
                a+=1; continue
            else:
                if bb<0xE8 and (bb&0xF0)==0 and (bb&0x0F)!=0:
                    if ch==5: n=0
                    elif ch==2: n=1
                    else: n=2; held=False
                    arg(n); a+=1+n; continue
                if 0xE8<=bb<0xF0 and ch!=5:
                    c=bb-0xE8
                    if c in (4,6,7):
                        if c in (6,7): fx=False
                        if c==4: held=True
                        a+=1; continue
                    if c==2: held=False
                    arg(1); a+=2; continue
                # note
                if ch==5:
                    if bb==0x20: a+=1; continue
                    if bb==0x10: arg(1); a+=2; continue
                    a+=1; continue
                if bb==0: a+=1; continue
                if held: a+=1; continue
                arg(1); a+=2; continue
    return
if __name__=='__main__':
    info = label_data.parse_dbg(label_data.build_dbg())
    streams=[]
    for b in (0x0F,0x1A,0x1B,0x1C,0x1D):
        bk = label_data.Bank(b, info)
        for addr,n in sorted(bk.labels.items()):
            if (n.startswith('sfx_') or n.startswith('song_')) and n.count('_')==2:
                ch=CH.index(n.split('_')[2]); streams.append((b,addr,ch,n.startswith('sfx_'),n))
    for b,a,ch,fx,n in streams:
        walk(b,a,ch,fx)
    c=Cdl.load(os.path.join(ROOT, 'cdl', 'tmnt3.cdl'))
    read=set()
    for b in (0x0F,0x1A,0x1B,0x1C,0x1D):
        for i in range(0x2000):
            o=b*0x2000+i
            if c.prg_a[o]&4 and c.prg_b[o]&0x40: read.add(o)
    covered=set(cover)
    print('%d streams; the walk reaches %d bytes; the driver read %d bytes of these banks in the traces' % (len(streams),len(covered),len(read)))
    miss=sorted(read-covered)
    def nm(o):
        b=o>>13; a=(o&0x1FFF)+(0xA000 if b==0x1A else 0xC000); return '%02X:%04X'%(b,a)
    # bank 26 below $B594 holds the driver, its tables and the headers
    m2=[o for o in miss if not ((o>>13)==0x1A and (o&0x1FFF)<0x1594)]
    print('stream bytes read by the driver (CDL) that the walk does not reach:', len(m2), ' '.join(nm(o) for o in m2[:60]))
    cf=[e for e in errors if e[0]=='conflict']
    print('bytes two streams disagree about:', len(cf), ' '.join('%s (%s/%s)' % (nm(int(e[1],16)),e[2],e[3]) for e in cf[:30]))
    rn=[e for e in errors if e[0]!='conflict']
    if rn: print('other problems:', rn[:10])
    # unreached bytes per bank (excluding headers/pointer tables in 1A < $B594 and the bank number byte)
    for b in (0x0F,0x1B,0x1C,0x1D,0x1A):
        # bank 26 from the song data on; bank 15 after its DPCM sample
        lo={0x1A:0x1594,0x0F:0x0FC1}.get(b,1)
        rng=[o for o in range(b*0x2000+lo,b*0x2000+0x2000)]
        un=[o for o in rng if o not in cover]
        # group
        runs=[];s=None;p=None
        for o in un:
            if s is None or o!=p+1:
                if s is not None: runs.append((s,p))
                s=o
            p=o
        if s is not None: runs.append((s,p))
        print('bank %02X: no stream reaches %d bytes in %d runs:'%(b,len(un),len(runs)), ' '.join('%s+%d'%(nm(x),y-x+1) for x,y in runs[:12]))
