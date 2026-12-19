; General Sound (of a ZX-MultiSound, a NeoGS, the classic card): the five
; effects as samples. Detection, the upload and every port access follow
; Zuma's driver, which works on the MultiSound: a command is done when bit 0
; of #BB clears; a data byte may be written when bit 7 of #BB is clear.
GsData equ #00b3
GsCmd equ #00bb
GsTimeout equ #ffff
GsVolume equ #40
GsZero equ #80              ; an unsigned sample at rest

; CF = 1: the card answered and holds the effects.
gsInit:
    ld a,#f3                ; reset. A bus without the card never clears bit 0.
    call gsCommand
    ret nc
    ld a,GsVolume
    call gsData
    ret nc
    ld a,#2b                ; master volume of the effects
    call gsCommand
    ret nc
    ld a,GsBase
    ld (gsPage),a
    ld bc,PAGE3
    out (c),a
    ld hl,#c000
    ld (gsPtr),hl
    xor a
    ld (gsIndex),a
.fx:
    call gsLoad
    ret nc
    ld hl,gsIndex
    inc (hl)
    ld a,(hl)
    cp GsFxCount
    jr c,.fx
    scf
    ret

; Upload effect (gsIndex) from the sample pages; they follow one another.
gsLoad:
    ld a,#38                ; new effect, unsigned sample. Its handle comes back in #B3.
    call gsCommand
    ret nc
    ld bc,GsData
    in a,(c)
    ld hl,gsIndex
    ld e,(hl)
    ld d,0
    ld hl,gsHandles
    add hl,de
    ld (hl),a
    call gsData
    ret nc
    ld a,#2e                ; the handle becomes the current effect
    call gsCommand
    ret nc
    ; The effect's own note, volume, priority and channel range reach the
    ; DAC when the effect starts, each as a spike of (value - #80). Measured
    ; in Unreal-NG, which runs the card's firmware 1.05b: with the note, #40,
    ; #C0 and #FF there (as Zuma sets them) every effect began with a
    ; full-scale click; with #80, the zero level, there is none. gsPlay gives
    ; the note and the volume in the play command instead.
    ld de,gsParams
.param:
    ld a,GsZero
    call gsData
    ret nc
    ld a,(de)
    call gsCommand
    ret nc
    inc de
    ld a,e
    cp low gsParamsEnd
    jr nz,.param
    ld a,(gsIndex)
    ld e,a
    add a,a
    add a,e
    ld e,a
    ld d,0
    ld ix,gsFxTable
    add ix,de
    ld a,#d1                ; open the stream
    call gsCommand
    ret nc
    ld e,(ix+0)
    ld d,(ix+1)             ; DE = blocks of 256 bytes
    ld hl,(gsPtr)
.block:
    ld b,0
.byte:
    ld a,(hl)
    inc hl
    push bc
    call gsData
    pop bc
    jr nc,.broken
    djnz .byte
    bit 7,h
    jr nz,.same             ; H wrapped to 0: the page is sent
    ld hl,gsPage
    inc (hl)
    ld a,(hl)
    ld bc,PAGE3
    out (c),a
    ld hl,#c000
.same:
    dec de
    ld a,d
    or e
    jr nz,.block
    ld (gsPtr),hl
    ld a,#d2                ; close the stream
    jp gsCommand
.broken:
    ld a,#d2
    call gsCommand
    or a
    ret

; A = effect 1..5 (gsRequest). An effect plays in a left and a right channel
; at once, as in Zuma; the next effect takes the other pair, so two effects
; can sound together.
gsPlay:
    dec a
    ld e,a
    ld d,0
    xor a
    ld (gsRequest),a
    ld a,(gsLost)
    or a
    ret nz
    ld hl,gsHandles
    add hl,de
    ld a,(hl)
    ld (gsHandle),a
    ld a,e
    add a,a
    add a,e
    ld e,a
    ld hl,gsFxTable+2
    add hl,de
    ld a,(hl)
    ld (gsNote),a
    ld a,(gsChannel)
    xor 1
    ld (gsChannel),a
    call .one
    ld a,(gsChannel)
    add a,2
.one:
    push af
    ld a,(gsHandle)
    call gsData
    pop bc
    jr nc,.lost
    ld a,b
    add a,#98               ; play in channel B with a note and a volume
    call gsCommand
    jr nc,.lost
    ld a,(gsNote)
    call gsData
    jr nc,.lost
    ld a,GsVolume
    call gsData
    ret c
.lost:
    ld a,1                  ; the card stopped answering: do not wait for it again
    ld (gsLost),a
    ret

; A = command. CF = 1 when the card took it. Changes BC, HL.
gsCommand:
    ld bc,GsCmd
    out (c),a
    ld hl,GsTimeout
.wait:
    in a,(c)
    rrca
    jr nc,.done
    dec hl
    ld a,h
    or l
    jr nz,.wait
    or a
    ret
.done:
    scf
    ret

; A = data byte. CF = 1 when written. Changes BC.
; The real card loses the byte when it is written before the wait (Zuma).
gsData:
    push hl
    push de
    ld e,a
    ld bc,GsCmd
    ld hl,GsTimeout
.wait:
    in a,(c)
    rlca
    jr nc,.ready
    dec hl
    ld a,h
    or l
    jr nz,.wait
    pop de
    pop hl
    or a
    ret
.ready:
    ld a,e
    ld bc,GsData
    out (c),a
    pop de
    pop hl
    scf
    ret

; Commands that set the current effect's note, volume, priority, first and last channel.
gsParams:
    db #40,#41,#45,#46,#47
gsParamsEnd:
    include "../Build/gsfx.inc"
gsHandles: ds GsFxCount
gsPage: db 0
gsPtr: dw 0
gsIndex: db 0
gsRequest: db 0
gsHandle: db 0
gsNote: db 0
gsChannel: db 0
gsLost: db 0
