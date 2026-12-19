; Sound, one tick per 1344 x 806 display refresh.
;
; Two cards are looked for at the start, each on its own:
; - two YM2203 on the AY ports (a ZX-MultiSound, a TurboSound FM), the way
;   Wild Commander's player finds them. With them the eight xDeviruchi tracks
;   play as FM; the barrel organ and the tape sound have no FM arrangement
;   and play on the same chips as on AY.
; - General Sound, the way Zuma finds it: it answers its reset command. With
;   it the effects are samples in General Sound.
; Without YM2203 the music plays on TurboSound, two AY:
; Chip 0 (#FF): A/B/C = Lead, Counter-melody, Bass.
; Chip 1 (#FE): A/B = Harmony voices, C = Crisp noise percussion & dedicated SFX.
; Without General Sound the effects play on channel C of chip 1. An FM track
; leaves that channel free: its drums are on the other chip.
FmTracks equ 8
; A YM2203 needs time after each port write. 12 x DJNZ at 14 MHz is the delay
; of R-Type's player, which plays on the same card.
FmDelay equ 12
; FM chip select, #FFFD: #F8 = first YM2203, #F9 = second. Bit 2 = 0 keeps
; the FM part on: the form that sounds on the card (found for R-Type). The AY
; selects #FF/#FE have bit 2 set, so an AY track leaves the FM part muted.
FmSelect equ #f8

; Called once, before the first tick.
soundInit:
    call fmDetect
    jr nc,.noFm
    ld a,1
    ld (fmCard),a
    ld hl,'F'+256*'M'
    ld (hudSound),hl
.noFm:
    call gsInit
    ret nc
    ld a,1
    ld (gsOn),a
    ld hl,'G'+256*'S'
    ld (hudSound+2),hl
    ret

; CF = 1: the AY ports hold YM2203. The test of Wild Commander's player
; (TFMDET): after the FM select the port reads the chip's status, whose bit 7
; (busy) is clear. An AY returns the #BF just written to its register 0, an
; empty bus #FF.
fmDetect:
    ld bc,#fffd
    ld a,FmSelect
    out (c),a
    call .wait
    xor a
    out (c),a
    call .wait
    ld b,#bf
    out (c),b
    call .wait
    ld b,#ff
    in a,(c)
    rlca
    ccf
    ret
.wait:
    push bc
    ld b,0
.spin:
    djnz .spin
    pop bc
    ret

sound:
    ld a,(extraPressed)
    and 8                   ; key M switches the music off and on
    jr z,.sameMusic
    ld hl,musicOff
    ld a,(hl)
    xor 1
    ld (hl),a
    ld a,255
    ld (lastTrack),a        ; switched on again, the track starts from its beginning
    call musicQuiet
    xor a
    ld (fmOn),a
.sameMusic:
    ld a,(gsRequest)
    or a
    call nz,gsPlay
    ld a,(musicOff)
    or a
    jr z,.music
    ld a,(gsOn)             ; no music: only the AY effects are left to play
    or a
    ret nz
    jp .effect
.music:
    ld a,(track)
    ld hl,lastTrack
    cp (hl)
    jp z,.continue
    ld (hl),a
    ld a,(fmCard)
    or a
    jr z,.ayStart
    call fmQuiet
    xor a
    ld (fmOn),a
    ld a,(lastTrack)
    cp FmTracks
    jr nc,.ayStart
    ld e,a
    ld d,0
    ld hl,fmFirst
    add hl,de
    ld a,(hl)
    ld (musicPage),a
    ld hl,#c000
    ld (musicPtr),hl
    xor a
    ld (musicWait),a
    ld (drumVol),a
    inc a
    ld (fmOn),a
.fmGo:
    call fmTick
    ld a,(gsOn)             ; without General Sound the effects play on the SSG part
    or a
    ret nz
    jp .effect
.ayStart:
    ld a,(lastTrack)
    add a,a
    add a,MusicBase
    ld (musicPage),a
    ld hl,#c000
    ld (musicPtr),hl
    xor a
    ld (musicWait),a
    call ayQuiet
    jr .play
.continue:
    ld a,(fmOn)
    or a
    jr nz,.fmGo
    ld hl,musicWait
    ld a,(hl)
    or a
    jr z,.play
    dec (hl)
    jp .effect
.play:
    ld a,(musicPage)
    ld bc,PAGE3
    out (c),a
    ld hl,(musicPtr)
    call readMusicByte
    cp #ff
    jr nz,.notLoop
    ld a,(lastTrack)
    add a,a
    add a,MusicBase
    ld (musicPage),a
    ld bc,PAGE3
    out (c),a
    ld hl,#c000
    call readMusicByte
.notLoop:
    bit 7,a
    jr z,.delta
    and #7f
    dec a
    ld (musicWait),a
    ld (musicPtr),hl
    jp .effect
.delta:
    ld (musicHdr),a
    and 7
    jr z,.chip1
    ld a,#ff
    call aySelect
    ld a,(musicHdr)
    bit 0,a
    jr z,.ch1
    ld d,0
    call applyVoice
.ch1:
    ld a,(musicHdr)
    bit 1,a
    jr z,.ch2
    ld d,1
    call applyVoice
.ch2:
    ld a,(musicHdr)
    bit 2,a
    jr z,.chip1
    ld d,2
    call applyVoice
.chip1:
    ld a,(musicHdr)
    and #18
    jr z,.drums
    ld a,#fe
    call aySelect
    ld a,(musicHdr)
    bit 3,a
    jr z,.ch4
    ld d,0
    call applyVoice
.ch4:
    ld a,(musicHdr)
    bit 4,a
    jr z,.drums
    ld d,1
    call applyVoice
.drums:
    ld (musicPtr),hl
    ld a,(musicHdr)
    bit 6,a
    jr z,.chkHat
    ld a,14
    ld (drumNoise),a
    ld a,10
    ld (drumVol),a
    jr .effect
.chkHat:
    bit 5,a
    jr z,.effect
    ld a,4
    ld (drumNoise),a
    ld a,7
    ld (drumVol),a
.effect:
    ; During an FM track the same chip is selected with its FM part left on.
    ld a,(fmOn)
    or a
    ld a,#fe
    jr z,.sfxChip
    ld a,FmSelect
.sfxChip:
    ld (sfxSelect),a
    call aySelect
    ld hl,(sfxPtr)
    ld a,h
    or l
    jr z,.drumOnly
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld a,d
    or e
    jr nz,.sfxPlay
    ld hl,0
    ld (sfxPtr),hl
    ld a,7
    ld e,#fc
    call ayWrite
    ld a,10
    ld e,0
    call ayWrite
    jr .finish
.sfxPlay:
    inc hl
    ld (sfxPtr),hl
    xor a
    ld (drumVol),a
    ld a,d
    and 15
    jr nz,.tone
    ld a,e
    cp 32
    jr nc,.tone
    ld a,6
    call ayWrite
    ld e,#dc
    ld a,7
    call ayWrite
    jr .level
.tone:
    push de
    ld a,7
    ld e,#f8
    call ayWrite
    pop de
    ld a,4
    call ayWrite
    ld a,d
    and 15
    ld e,a
    ld a,5
    call ayWrite
.level:
    ld a,d
    rrca
    rrca
    rrca
    rrca
    and 15
    ld e,a
    ld a,10
    call ayWrite
    jr .finish
.drumOnly:
    ld a,(drumVol)
    or a
    jr z,.drumOff
    push af
    ld a,(drumNoise)
    ld e,a
    ld a,6
    call ayWrite
    ld a,7
    ld e,#dc
    call ayWrite
    pop af
    ld e,a
    sub 3
    jr nc,.drumKeep
    xor a
.drumKeep:
    ld (drumVol),a
    ld a,10
    call ayWrite
    jr .finish
.drumOff:
    ld a,7
    ld e,#fc
    call ayWrite
    ld a,10
    ld e,0
    call ayWrite
.finish:
    ld a,(sfxSelect)
    or 1                    ; the other chip: #FF, or #F9 during an FM track
aySelect:
    ld bc,#fffd
    out (c),a
    ret
ayWrite:
    ld bc,#fffd
    out (c),a
    ld b,#bf
    out (c),e
    ret

; One tick of an FM stream (tools/fm_music.py): register writes for the two
; YM2203 up to the end-of-tick token. A tick never crosses a page.
fmTick:
    ld hl,musicWait
    ld a,(hl)
    or a
    jr z,.play
    dec (hl)
    ret
.play:
    ld a,(musicPage)
    ld bc,PAGE3
    out (c),a
    ld hl,(musicPtr)
.next:
    ld a,(hl)
    inc hl
    cp #c0
    jr nc,.control
    ld bc,#fffd
    out (c),a
    ld b,FmDelay
.afterReg:
    djnz .afterReg
    ld a,(hl)
    inc hl
    ld b,#bf
    out (c),a
    ld b,FmDelay
.afterValue:
    djnz .afterValue
    jp .next
.control:
    cp #d0
    jr nc,.end
    add a,FmSelect-#c0
    ld bc,#fffd
    out (c),a
    ld b,FmDelay
.afterSelect:
    djnz .afterSelect
    jp .next
.end:
    cp #fe
    jr nc,.jump
    sub #d0
    ld (musicWait),a
    ld (musicPtr),hl
    ret
.jump:
    ld hl,musicPage
    jr z,.nextPage
    ld a,(lastTrack)        ; #FF: the track starts again
    ld e,a
    ld d,0
    ld hl,fmFirst
    add hl,de
    ld a,(hl)
    dec a
    ld hl,musicPage
    ld (hl),a
.nextPage:
    inc (hl)
    ld a,(hl)
    ld bc,PAGE3
    out (c),a
    ld hl,#c000
    jp .next

; Silence the music: both AY, or both YM2203.
musicQuiet:
    ld a,(fmCard)
    or a
    jr nz,fmQuiet
ayQuiet:
    xor a
    ld (drumVol),a
    ld a,#fe
    call aySelect
    ld a,7
    ld e,#fc
    call ayWrite
    ld a,8
    ld e,0
    call ayWrite
    ld a,9
    ld e,0
    call ayWrite
    ld a,10
    ld e,0
    call ayWrite
    ld a,#ff
    call aySelect
    ld a,7
    ld e,#f8
    call ayWrite
    ld a,8
    ld e,0
    call ayWrite
    ld a,9
    ld e,0
    call ayWrite
    ld a,10
    ld e,0
    jp ayWrite

; Key off the six FM channels and mute the SSG part of both chips.
fmQuiet:
    ld a,FmSelect
    call .chip
    ld a,FmSelect+1
.chip:
    ld bc,#fffd
    out (c),a
    ld b,FmDelay
.afterSelect:
    djnz .afterSelect
    ld hl,fmQuietData
    ld d,fmQuietLen
.reg:
    ld a,(hl)
    inc hl
    ld bc,#fffd
    out (c),a
    ld b,FmDelay
.afterReg:
    djnz .afterReg
    ld a,(hl)
    inc hl
    ld b,#bf
    out (c),a
    ld b,FmDelay
.afterValue:
    djnz .afterValue
    dec d
    jr nz,.reg
    ret
fmQuietData:
    db #2d,0                ; prescaler /6: the pitch the streams are made for
    db #27,0                ; channel 3 as the others, timers off
    db #28,0,#28,1,#28,2    ; key off
    db 8,0,9,0,10,0         ; SSG volumes
    db 7,#3f                ; SSG tones and noise off
fmQuietLen equ ($-fmQuietData)/2
fmFirst:
    db FmPage0,FmPage1,FmPage2,FmPage3,FmPage4,FmPage5,FmPage6,FmPage7

; Read next stream byte from PAGE3 (#C000..#FFFF), auto-advancing musicPage on 16KB wrap.
readMusicByte:
    ld a,(hl)
    inc hl
    bit 7,h
    ret nz
    ld hl,#c000
    push af
    ld a,(musicPage)
    inc a
    ld (musicPage),a
    ld bc,PAGE3
    out (c),a
    pop af
    ret

; A single byte 0..15 updates volume without reprogramming the oscillator.
; A nonzero high nibble starts a packed big-endian pitch and volume.
applyVoice:
    call readMusicByte
    cp 16
    jr c,.volume
    push af
    call readMusicByte
    ld e,a
    ld a,d
    add a,a
    call ayWrite
    pop af
    push af
    and 15
    ld e,a
    ld a,d
    add a,a
    inc a
    call ayWrite
    pop af
    rrca
    rrca
    rrca
    rrca
    and 15
.volume:
    ld e,a
    ld a,d
    add a,8
    jp ayWrite

; A = 1 pickup, 2 ui tick, 3 locked, 4 hurt/death, 5 win fanfare.
; With General Sound the next tick plays it there.
playSfx:
    ld hl,gsOn
    bit 0,(hl)
    jr z,.ay
    ld (gsRequest),a
    ret
.ay:
    dec a
    add a,a
    ld e,a
    ld d,0
    ld hl,sfxTable
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld (sfxPtr),de
    ret

sfxTable:
    dw sfxPickup,sfxTick,sfxLocked,sfxHurt,sfxWin
    include "../Build/effects.inc"
gsOn: db 0                  ; 1 = General Sound was found and holds the effects
fmCard: db 0                ; 1 = the AY ports hold YM2203: FM music
sfxSelect: db #fe
fmOn: db 0                  ; 1 = the current track is an FM stream
musicOff: db 0              ; 1 = switched off with key M
track: db 0
lastTrack: db 255
musicPage: db MusicBase
musicPtr: dw #c000
musicWait: db 0
musicHdr: db 0
sfxPtr: dw 0
drumVol: db 0
drumNoise: db 6
