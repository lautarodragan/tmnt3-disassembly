"""The 6502 (2A03) instruction set: the 151 documented opcodes.

OPCODES[op] = (mnemonic, mode).  Undocumented ("illegal") opcodes are not in
the table: the disassembler treats them as "not code".

Modes: imp (implied), acc (accumulator), imm, zp, zpx, zpy, abs, absx, absy,
ind (jmp ($nnnn)), izx ((zp,x)), izy ((zp),y), rel (branches).
"""

MODE_LEN = {
    'imp': 0, 'acc': 0, 'imm': 1, 'zp': 1, 'zpx': 1, 'zpy': 1,
    'abs': 2, 'absx': 2, 'absy': 2, 'ind': 2, 'izx': 1, 'izy': 1, 'rel': 1,
}

_TABLE = """
00 brk imp  01 ora izx  05 ora zp   06 asl zp   08 php imp  09 ora imm
0A asl acc  0D ora abs  0E asl abs  10 bpl rel  11 ora izy  15 ora zpx
16 asl zpx  18 clc imp  19 ora absy 1D ora absx 1E asl absx 20 jsr abs
21 and izx  24 bit zp   25 and zp   26 rol zp   28 plp imp  29 and imm
2A rol acc  2C bit abs  2D and abs  2E rol abs  30 bmi rel  31 and izy
35 and zpx  36 rol zpx  38 sec imp  39 and absy 3D and absx 3E rol absx
40 rti imp  41 eor izx  45 eor zp   46 lsr zp   48 pha imp  49 eor imm
4A lsr acc  4C jmp abs  4D eor abs  4E lsr abs  50 bvc rel  51 eor izy
55 eor zpx  56 lsr zpx  58 cli imp  59 eor absy 5D eor absx 5E lsr absx
60 rts imp  61 adc izx  65 adc zp   66 ror zp   68 pla imp  69 adc imm
6A ror acc  6C jmp ind  6D adc abs  6E ror abs  70 bvs rel  71 adc izy
75 adc zpx  76 ror zpx  78 sei imp  79 adc absy 7D adc absx 7E ror absx
81 sta izx  84 sty zp   85 sta zp   86 stx zp   88 dey imp  8A txa imp
8C sty abs  8D sta abs  8E stx abs  90 bcc rel  91 sta izy  94 sty zpx
95 sta zpx  96 stx zpy  98 tya imp  99 sta absy 9A txs imp  9D sta absx
A0 ldy imm  A1 lda izx  A2 ldx imm  A4 ldy zp   A5 lda zp   A6 ldx zp
A8 tay imp  A9 lda imm  AA tax imp  AC ldy abs  AD lda abs  AE ldx abs
B0 bcs rel  B1 lda izy  B4 ldy zpx  B5 lda zpx  B6 ldx zpy  B8 clv imp
B9 lda absy BA tsx imp  BC ldy absx BD lda absx BE ldx absy C0 cpy imm
C1 cmp izx  C4 cpy zp   C5 cmp zp   C6 dec zp   C8 iny imp  C9 cmp imm
CA dex imp  CC cpy abs  CD cmp abs  CE dec abs  D0 bne rel  D1 cmp izy
D5 cmp zpx  D6 dec zpx  D8 cld imp  D9 cmp absy DD cmp absx DE dec absx
E0 cpx imm  E1 sbc izx  E4 cpx zp   E5 sbc zp   E6 inc zp   E8 inx imp
E9 sbc imm  EA nop imp  EC cpx abs  ED sbc abs  EE inc abs  F0 beq rel
F1 sbc izy  F5 sbc zpx  F6 inc zpx  F8 sed imp  F9 sbc absy FD sbc absx
FE inc absx
"""

OPCODES = {}
_t = _TABLE.split()
for _i in range(0, len(_t), 3):
    OPCODES[int(_t[_i], 16)] = (_t[_i + 1], _t[_i + 2])
assert len(OPCODES) == 151, len(OPCODES)

BRANCHES = {'bpl', 'bmi', 'bvc', 'bvs', 'bcc', 'bcs', 'bne', 'beq'}
# instructions after which execution does not fall through
ENDS = {'rts', 'rti', 'jmp', 'brk'}
# instructions that write their memory operand
STORES = {'sta', 'stx', 'sty'}
RMW = {'asl', 'lsr', 'rol', 'ror', 'inc', 'dec'}


def operand_len(op):
    return MODE_LEN[OPCODES[op][1]]
