; iNES header (16 bytes): 16 x 16 KB PRG ROM, 32 x 8 KB CHR ROM, mapper 4
; (MMC3), horizontal mirroring bit clear (MMC3 sets the mirroring itself),
; no battery, no trainer.

.segment "HEADER"
    .byte "NES", $1A
    .byte 16            ; PRG ROM, 16 KB units
    .byte 32            ; CHR ROM, 8 KB units
    .byte $40           ; flags 6: mapper number low nibble 4
    .byte $00           ; flags 7: mapper number high nibble 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
