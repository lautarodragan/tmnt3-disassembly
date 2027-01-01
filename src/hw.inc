; hw.inc -- every access the game makes to the NES hardware goes through one
; of these macros:
;
;   <class>_<instruction> REGISTER [, index]
;
; classes: ppu (PPUCTRL ... PPUDATA), oamdma, apu ($4000-$4015), joy
; (JOY1/JOY2), mmc3_bank ($8000/$8001), mmc3_mirroring ($A000/$A001),
; mmc3_irq ($C000-$E001).
;
; Each macro assembles to the one instruction it names, byte for byte (the
; build is checked against tmnt3.sha1). They give every hardware access a
; name by the kind of register it touches, so that the accesses can be
; listed, counted, and, in a derived build, replaced all at once by
; defining the same macros differently.

.macro ppu_sta reg
    sta reg
.endmacro
.macro ppu_stx reg
    stx reg
.endmacro
.macro ppu_sty reg
    sty reg
.endmacro
.macro ppu_lda reg
    lda reg
.endmacro
.macro ppu_ldy reg
    ldy reg
.endmacro
.macro oamdma_sty reg
    sty reg
.endmacro
.macro apu_sta reg, index
    .ifblank index
        sta reg
    .else
        sta reg,index
    .endif
.endmacro
.macro apu_sty reg
    sty reg
.endmacro
.macro joy_lda reg
    lda reg
.endmacro
.macro joy_sta reg
    sta reg
.endmacro
.macro joy_sty reg
    sty reg
.endmacro
.macro mmc3_bank_sta reg
    sta reg
.endmacro
.macro mmc3_bank_stx reg
    stx reg
.endmacro
.macro mmc3_bank_sty reg
    sty reg
.endmacro
.macro mmc3_mirroring_sta reg
    sta reg
.endmacro
.macro mmc3_mirroring_sty reg
    sty reg
.endmacro
.macro mmc3_irq_sta reg, index
    .ifblank index
        sta reg
    .else
        sta reg,index
    .endif
.endmacro
.macro mmc3_irq_sty reg
    sty reg
.endmacro
