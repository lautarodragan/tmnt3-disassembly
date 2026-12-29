; TMNT III: The Manhattan Project (NES, USA) -- the whole cartridge.
; One translation unit: every bank file is included here, so labels are
; visible across banks. Layout: src/tmnt3.cfg (book: Cartridge).

.ifdef SNES
.setcpu "65816"                 ; the SNES build (make snes): the same code, native mode
.include "rt_symbols.inc"       ; the runtime's entry points (generated: build/snes/)
.else
.setcpu "6502"
.endif

.include "nes.inc"
.include "hw.inc"
.include "ram.inc"

.include "header.asm"
.include "bank_00.asm"
.include "bank_01.asm"
.include "bank_02.asm"
.include "bank_03.asm"
.include "bank_04.asm"
.include "bank_05.asm"
.include "bank_06.asm"
.include "bank_07.asm"
.include "bank_08.asm"
.include "bank_09.asm"
.include "bank_0A.asm"
.include "bank_0B.asm"
.include "bank_0C.asm"
.include "bank_0D.asm"
.include "bank_0E.asm"
.include "bank_0F.asm"
.include "bank_10.asm"
.include "bank_11.asm"
.include "bank_12.asm"
.include "bank_13.asm"
.include "bank_14.asm"
.include "bank_15.asm"
.include "bank_16.asm"
.include "bank_17.asm"
.include "bank_18.asm"
.include "bank_19.asm"
.include "bank_1A.asm"
.include "bank_1B.asm"
.include "bank_1C.asm"
.include "bank_1D.asm"
.include "bank_1E.asm"
.include "bank_1F.asm"
.include "chr.asm"
