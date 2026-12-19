; Keep the Kempston layout in the whole game. Bits 0..7:
; right, left, down, up, action, run, inventory/back, start.
inputInit:
    ld bc,#eff7
    ld a,#80
    out (c),a
    ld bc,#dff7
    ld a,12
    out (c),a
    ld bc,#bff7
    ld a,1
    out (c),a
    ld bc,#dff7
    ld a,#f0
    out (c),a
    ld bc,#bff7
    ld a,2
    out (c),a
    ret

scan:
    ld bc,#eff7
    ld a,#80
    out (c),a
    ld bc,#dff7
    ld a,#f0
    out (c),a
    ld bc,#bff7
    ld d,24
.more:
    in a,(c)
    or a
    jr z,.matrix
    cp #ff
    jr z,.overflow
    cp #e0
    jr z,.extend
    cp #f0
    jr z,.release
    ld hl,psTable
    ld e,a
    ; With NumLock on, arrows arrive as E0 12 E0 74. The extended
    ; code 12 is a fake Shift and must not select running.
    cp #12
    jr nz,.find
    ld a,(extended)
    or a
    jr nz,.done
.find:
    ld a,(hl)
    or a
    jr z,.findExtra
    cp e
    inc hl
    jr z,.set
    inc hl
    jr .find
.set:
    ld e,(hl)
    ld hl,psState
    jr .apply
.findExtra:
    ld hl,psExtraTable
.feLoop:
    ld a,(hl)
    or a
    jr z,.done
    cp e
    inc hl
    jr z,.setExtra
    inc hl
    jr .feLoop
.setExtra:
    ld e,(hl)
    ld hl,psExtra
.apply:
    ld a,(released)
    or a
    jr z,.make
    ld a,e
    cpl
    and (hl)
    jr .store
.make:
    ld a,e
    or (hl)
.store:
    ld (hl),a
.done:
    xor a
    ld (released),a
    ld (extended),a
.next:
    dec d
    jr nz,.more
    jr .matrix
.extend:
    ld (extended),a
    jr .next
.release:
    ld (released),a
    jr .next
.overflow:
    xor a
    ld (psState),a
    ld (psExtra),a
    ld (released),a
    ld (extended),a
.matrix:
    ld a,(psExtra)
    ld d,a
    in a,(#1f)
    cp #ff
    jr nz,.joy
    xor a
.joy:
    ld hl,psState
    or (hl)
    ld e,a
    ld bc,#dffe
    in a,(c)
    bit 0,a
    jr nz,$+4
    set 0,e
    bit 1,a
    jr nz,$+4
    set 1,e
    bit 2,a
    jr nz,$+4
    set 6,e
    ld b,#fb
    in a,(c)
    bit 0,a
    jr nz,$+4
    set 3,e
    ld b,#fd
    in a,(c)
    bit 0,a
    jr nz,$+4
    set 2,e
    bit 1,a
    jr nz,$+4
    set 0,d
    bit 2,a
    jr nz,$+4
    set 2,d
    ld b,#7f
    in a,(c)
    bit 0,a
    jr nz,$+4
    set 4,e
    bit 1,a
    jr nz,$+4
    set 5,e
    bit 2,a
    jr nz,$+4
    set 3,d
    ld b,#fe
    in a,(c)
    ld l,a
    ld b,#bf
    in a,(c)
    bit 0,a
    jr nz,$+4
    set 4,e
    bit 1,a
    jr nz,$+4
    set 1,d
    ; Cursor 5/6/7/8 and 0 (Fire) also work with the Spectrum keyboard matrix.
    ld b,#f7
    in a,(c)
    ld h,a
    bit 4,a
    jr nz,$+4
    set 1,e
    ld b,#ef
    in a,(c)
    bit 4,a
    jr nz,$+4
    set 2,e
    bit 3,a
    jr nz,$+4
    set 3,e
    bit 2,a
    jr nz,$+4
    set 0,e
    bit 0,a
    jr nz,$+4
    set 4,e
    ; Arrow keys reach the matrix as Caps Shift + 5..8 (TS-Conf PS/2
    ; controller, Unreal-NG). Caps Shift selects running only on its own,
    ; otherwise every arrow press would double the walking speed.
    or #e3
    ld c,a
    ld a,h
    or #ef
    and c
    inc a
    jr nz,.cursor
    bit 0,l
    jr nz,.cursor
    set 5,e
.cursor:
    ld a,(held)
    cpl
    and e
    ld (pressed),a
    ld a,e
    ld (held),a
    ld a,(extraHeld)
    cpl
    and d
    ld (extraPressed),a
    ld a,d
    ld (extraHeld),a
    ret
psTable:
    db #74,1,#6b,2,#72,4,#75,8,#4d,1,#44,2,#1c,4,#15,8
    db #29,16,#5a,16,#11,32,#12,32,#43,64,#76,64,0
; S, L, D, M: save, load, timing overlay, music.
psExtraTable:
    db #1b,1,#4b,2,#23,4,#3a,8,0
psState: db 0
psExtra: db 0
released: db 0
extended: db 0
held: db 0
pressed: db 0
extraHeld: db 0
extraPressed: db 0
