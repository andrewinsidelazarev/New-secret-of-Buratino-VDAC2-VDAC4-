; Timing overlay, off by default, switched with key D. Times every
; part of the main loop with the FT812 clock (REG_CLOCK, 60 MHz) and shows,
; once per 59 refreshes, the number of loop passes and the longest time of
; each part in tenths of a millisecond. One refresh lasts 16.9 ms.
;   UPS  loop passes per 59 refreshes (59 = every refresh)
;   UPD  scan + update   SND sound   REN render   DL display list upload
;   ALL  from the end of the DLSWAP wait to the DLSWAP write
;   FMGS / AYGS / AYAY  the music on YM2203 or on AY, the effects in
;        General Sound or on AY
HudCols equ 22

; HL = 3-byte slot <- low 24 bits of REG_CLOCK. Keeps DE (the end of the
; display list after render).
hudStamp:
    ld a,(hudOn)
    or a
    ret z
    push de
    push hl
    FT_RD_REG32 FT_REG_CLOCK
    pop hl
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld (hl),c
    pop de
    ret

; Called after FT_REG_DLSWAP is written. Key D switches the overlay at the
; end of a pass, so the next pass starts with all stamps.
hudAccount:
    ld a,(extraPressed)
    and 4
    jr z,.same
    ld a,(hudOn)
    xor 1
    ld (hudOn),a
    jp hudReset
.same:
    ld a,(hudOn)
    or a
    ret z
    ld hl,hudT4
    call hudStamp
    ld hl,hudLoops
    inc (hl)
    ld hl,hudPairs
    ld b,5
.pair:
    push bc
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    push hl
    ld h,b
    ld l,c
    ex de,hl                ; HL = later, DE = earlier
    ld a,(de)
    ld c,a
    ld a,(hl)
    sub c
    ld (hudD),a
    inc hl
    inc de
    ld a,(de)
    ld c,a
    ld a,(hl)
    sbc a,c
    ld (hudD+1),a
    inc hl
    inc de
    ld a,(de)
    ld c,a
    ld a,(hl)
    sbc a,c
    ld (hudD+2),a
    pop hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    push hl
    ex de,hl                ; HL = max slot
    push hl
    ld a,(hudD)
    ld c,a
    ld a,(hl)
    sub c
    inc hl
    ld a,(hudD+1)
    ld c,a
    ld a,(hl)
    sbc a,c
    inc hl
    ld a,(hudD+2)
    ld c,a
    ld a,(hl)
    sbc a,c
    pop de
    jr nc,.keep
    ld hl,hudD
    ld bc,3
    ldir
.keep:
    pop hl
    pop bc
    djnz .pair
    FT_RD_REG8 FT_REG_FRAMES
    ld hl,hudMark
    sub (hl)
    cp 59
    ret c
    ld de,hudText+4
    ld a,(hudLoops)
    call hudInt
    ld de,hudText+12
    ld hl,hudMax
    call hudMs
    ld de,hudText+HudCols+4
    ld hl,hudMax+3
    call hudMs
    ld de,hudText+HudCols+15
    ld hl,hudMax+6
    call hudMs
    ld de,hudText+2*HudCols+3
    ld hl,hudMax+9
    call hudMs
    ld de,hudText+2*HudCols+14
    ld hl,hudMax+12
    call hudMs
hudReset:
    FT_RD_REG8 FT_REG_FRAMES
    ld (hudMark),a
    xor a
    ld (hudLoops),a
    ld hl,hudMax
    ld b,15
.clear:
    ld (hl),a
    inc hl
    djnz .clear
    ret

; (HL) = 24-bit FT812 ticks -> "ddd.d" ms at DE
hudMs:
    ld a,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld c,(hl)
    ld l,a
    ld h,b                  ; C:HL
    push de
    ld de,0
    ld b,24
.bit:
    add hl,hl
    rl c
    rl e
    rl d
    ld a,e
    sub 6000 & 255
    ld a,d
    sbc a,6000 >> 8
    jr c,.next
    ld a,e
    sub 6000 & 255
    ld e,a
    ld a,d
    sbc a,6000 >> 8
    ld d,a
    inc l
.next:
    djnz .bit
    pop de
    ld bc,-1000
    call hudDigit
    ld bc,-100
    call hudDigit
    ld bc,-10
    call hudDigit
    ld a,'.'
    ld (de),a
    inc de
    ld a,l
    add a,'0'
    ld (de),a
    ret

; A -> "ddd" at DE
hudInt:
    ld l,a
    ld h,0
    ld bc,-100
    call hudDigit
    ld bc,-10
    call hudDigit
    ld a,l
    add a,'0'
    ld (de),a
    ret

hudDigit:
    ld a,'0'-1
.d:
    inc a
    add hl,bc
    jr c,.d
    sbc hl,bc
    ld (de),a
    inc de
    ret

; DE = end of the display list (after DISPLAY). Appends the text in the
; game's own font (as render.lines draws it), ends the list again.
HudX equ 8
HudY equ 8
HudPitch equ 36
hudDraw:
    ld a,(hudOn)
    or a
    ret z
    dec de
    dec de
    dec de
    dec de
    ld hl,hudHead
    ld bc,hudHeadLen
    ldir
    emit FontDL, FontDLLen
    ld hl,hudTail
    ld bc,hudTailLen
    ldir
    ld hl,hudText
    ld bc,HudY
    ld (drawY),bc
    ld c,3
.line:
    push bc
    ld bc,HudX
    ld (drawX),bc
    ld b,HudCols
.char:
    push bc
    ld a,(hl)
    inc hl
    cp ' '
    jr z,.skip
    cp 'A'
    jr c,.ascii
    push hl
    sub 'A'
    ld l,a
    ld h,0
    ld bc,hudRoman
    add hl,bc
    ld a,(hl)
    pop hl
    jr .cell
.ascii:
    sub 32
.cell:
    ld (de),a
    inc de
    xor a
    ld (de),a
    inc de
    ld (de),a
    inc de
    ld a,6
    ld (de),a
    inc de
    push hl
    ld hl,(drawX)
    call vertex
    pop hl
.skip:
    push hl
    ld hl,(drawX)
    ld bc,16
    add hl,bc
    ld (drawX),hl
    pop hl
    pop bc
    djnz .char
    push hl
    ld hl,(drawY)
    ld bc,HudPitch
    add hl,bc
    ld (drawY),hl
    pop hl
    pop bc
    dec c
    jr nz,.line
    xor a
    ld (de),a
    inc de
    ld (de),a
    inc de
    ld (de),a
    inc de
    ld (de),a
    inc de
    ret

hudRoman:
    db 65,87,83,96,69,97,98,78,99,100,75,101,77,102,79,82,103,104,105,84,106,108,107,72,109,110
hudHead:
    dd #1B000000                    ; SCISSOR_XY 0,0
    dd #1C000000 | (1024 << 12) | 768
    dd #15000100,#16000000,#17000000,#18000000,#19000100,#1A000000
    dd #27000000,#2B000000,#2C000000 ; VERTEX_FORMAT 0, no translation
    dd #0A0700FF                    ; STENCIL_FUNC ALWAYS
    dd #09000700                    ; ALPHA_FUNC ALWAYS
    dd #0B000014                    ; BLEND_FUNC SRC_ALPHA, ONE_MINUS_SRC_ALPHA
    dd #100000FF                    ; COLOR_A 255
    dd #04000000                    ; black
    dd #1F000009                    ; RECTS
    ; render.vertex doubles X (logical units), so the box is in pixels: 2 * X.
    dd #40000000 | ((2 * HudX - 8) << 15) | (HudY - 6)
    dd #40000000 | ((2 * (HudX + HudCols * 16) + 8) << 15) | (HudY + 3 * HudPitch + 2)
hudHeadLen equ $-hudHead
hudTail:
    dd #04FFFF00                    ; yellow
    dd #1F000001                    ; BITMAPS
hudTailLen equ $-hudTail

hudText:
    db "UPS --- UPD ---.- "
hudSound:
    db "AYAY"
    db "SND ---.-  REN ---.-  "
    db "DL ---.-  ALL ---.- MS"
    assert $-hudText == 3*HudCols
hudPairs:
    dw hudT1,hudT0,hudMax
    dw hudT2,hudT1,hudMax+3
    dw hudT3,hudT2,hudMax+6
    dw hudT4,hudT3,hudMax+9
    dw hudT4,hudT0,hudMax+12
hudT0: ds 3
hudT1: ds 3
hudT2: ds 3
hudT3: ds 3
hudT4: ds 3
hudD: ds 3
hudMax: ds 15
hudOn: db 0
hudLoops: db 0
hudMark: db 0
