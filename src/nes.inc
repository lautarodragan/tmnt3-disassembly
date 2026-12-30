; NES hardware registers (2C02 PPU, 2A03 APU/IO) and the MMC3 mapper's.

; PPU
PPUCTRL     = $2000
PPUMASK     = $2001
PPUSTATUS   = $2002
OAMADDR     = $2003
OAMDATA     = $2004
PPUSCROLL   = $2005
PPUADDR     = $2006
PPUDATA     = $2007

; APU
SQ1_VOL     = $4000
SQ1_SWEEP   = $4001
SQ1_LO      = $4002
SQ1_HI      = $4003
SQ2_VOL     = $4004
SQ2_SWEEP   = $4005
SQ2_LO      = $4006
SQ2_HI      = $4007
TRI_LINEAR  = $4008
APU_UNUSED_4009 = $4009
TRI_LO      = $400A
TRI_HI      = $400B
NOISE_VOL   = $400C
APU_UNUSED_400D = $400D
NOISE_LO    = $400E
NOISE_HI    = $400F
DMC_FREQ    = $4010
DMC_RAW     = $4011
DMC_START   = $4012
DMC_LEN     = $4013
OAMDMA      = $4014
SND_CHN     = $4015
JOY1        = $4016
JOY2        = $4017            ; read: controller 2; write: APU frame counter

; MMC3 (writes to ROM space; each register is mirrored over its 8 KB
; range, even/odd addresses)
MMC3_BANK_SELECT     = $8000  ; bits 0-2: register R0-R7; bit 6: PRG mode; bit 7: CHR A12 inversion
MMC3_BANK_DATA       = $8001  ; value for the selected register
MMC3_MIRRORING       = $A000  ; 0 vertical, 1 horizontal
MMC3_PRG_RAM_PROTECT = $A001

.ifdef SNES
VERIFY_RNG_MAILBOX   = rt_verify_rng  ; (the SNES VERIFY build: the runtime's, snes/runtime/verify.asm)
.else
VERIFY_RNG_MAILBOX   = $6000  ; VERIFY builds: random_hi, random_lo from here (reset_handler)
.endif
VERIFY_PAD_MAILBOX   = $6002  ; VERIFY NES builds: pad 1, pad 2 from here (read_joypad_bits)
MMC3_IRQ_LATCH       = $C000
MMC3_IRQ_RELOAD      = $C001
MMC3_IRQ_DISABLE     = $E000  ; also acknowledges a pending IRQ
MMC3_IRQ_ENABLE      = $E001

; Every bank the game maps at $A000 starts with the byte $20 + its number,
; which is also the value to write to R7 to map it (book: The cartridge).
BANK_NUMBER_A000     = $A000

; Bank numbers from labels (the PRG memory areas of src/tmnt3.cfg have bank =
; attributes; ld65 resolves .bank). BANK_NUMBER(label): $20 + the bank of
; label, the value of that bank's number byte and what map_bank_a000 takes;
; PAIR_NUMBER(label): what map_bank_pair / push_bank_pair take for the pair
; holding label (its even bank at $A000, the odd one at $C000). Only
; PAIR_NUMBER for a label in the odd bank of a pair (tools/shift.py links a
; pair as one area, whose bank is the even one).
.define BANK_NUMBER(label) <($20 + .bank(label))
.define PAIR_NUMBER(label) <($20 + (.bank(label) & $FE))
