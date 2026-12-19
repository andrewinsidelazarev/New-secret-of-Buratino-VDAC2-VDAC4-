; All coordinates below are logical. VERTEX_FORMAT 0, VERTEX2F(x*2,y*2).
; DE always points to the next word in the display-list buffer.
    macro emit label?, bytes?
    ld hl,label?
    ld bc,bytes?
    ldir
    endm

render:
    ld a,42
    ld (linePitch),a
    ld de,dl
    ld a,(mode)
    or a
    jr nz,.notTitle
    emit TitleDL, TitleDLLen
    ld a,(titleDelay)
    or a
    jp nz,.endDL
    emit ChooseDL, ChooseDLLen
    emit FontDL, FontDLLen
    emit AquaDL, AquaDLLen
    ld hl,msgLanguage
    ld bc,346
    call lines
    emit WhiteDL, WhiteDLLen
    ld a,(hasSave)
    or a
    ld hl,msgTitleHint
    jr z,.hint
    ld hl,msgTitleSave
.hint:
    ld bc,392
    call lines
    jp .endDL
.notTitle:
    cp 5
    jr nz,.scene
    emit StartDL, StartDLLen
    ld bc,280
    call dialogAt
    jp .endDL
.scene:
    cp 3
    jr nz,.testIntro
    ld a,(usePrompt)
    or a
    jr z,.world
    call selectPanel
    jp .endDL
.testIntro:
    cp 2
    jr nz,.world
    call isIntro
    jr nc,.world
    call introPanel
    jp .endDL
.world:
    emit StartDL, StartDLLen
    ld hl,(pixel)
    ld bc,-256
    add hl,bc
    ld a,h
    and 15
    ld h,a
    ld (camera),hl
    ; Darken zone 3 dungeons until Pierrot's night-vision glasses (flag 22) are found.
    ld a,(mode)
    cp 6
    jr z,.festive
    call getZoneBg
    cp 3
    jr nz,.lit
    ld a,(flags+22)
    or a
    jr nz,.lit
    emit DimDL, DimDLLen
    jr .lit
.festive:
    ; Festive holiday pulse on the New Year Theatre Molniya finale.
    ld a,(tick)
    and 16
    jr z,.lit
    emit FestiveDL, FestiveDLLen
.lit:
    call backdrop
    emit TileSizeDL, TileSizeDLLen
    ld hl,0
    ld (drawY),hl
    ld hl,(camera)
    ld a,l
    and 63
    ld l,a
    xor a
    sub l
    ld l,a
    sbc a,a
    ld h,a
    ld (startX),hl
    ld hl,(camera)
    add hl,hl
    add hl,hl
    ld a,h
    ld (first),a
    ld a,4
    ld (rowsLeft),a
.row:
    ld hl,(startX)
    ld (drawX),hl
    ld a,(first)
    ld (tileIndex),a
    ld a,9
    ld (colsLeft),a
.tile:
    ld a,(tileIndex)
    ld l,a
    ld h,high rowBuf
    ld c,(hl)
    inc c
    jr z,.blank
    dec c
    ld h,high curAnimTile
    ld l,c
    ld a,(hl)
    cp 255
    jr z,.normal
    ld hl,AnimDL
    jr .draw
.normal:
    ld a,(language)
    or a
    jr z,.baseTile
    ld b,0
    ld hl,LangTileMap
    add hl,bc
    ld a,(hl)
    cp 255
    jr z,.baseTile
    ld hl,LangTileDL
    jr .draw
.baseTile:
    ld a,c
    ld hl,TileDL
.draw:
    call descriptor
    ld hl,(drawX)
    call worldVertex
    jr .step
.blank:
    ld hl,(drawX)
.step:
    ld bc,64
    add hl,bc
    ld (drawX),hl
    ld a,(tileIndex)
    ld b,a
    inc a
    xor b
    and 63
    xor b
    ld (tileIndex),a
    ld hl,colsLeft
    dec (hl)
    jr nz,.tile
    ld hl,first
    ld a,(hl)
    add a,64
    ld (hl),a
    ld hl,(drawY)
    ld bc,128
    add hl,bc
    ld (drawY),hl
    ld hl,rowsLeft
    dec (hl)
    jp nz,.row
    call npcs
    emit BasePaletteDL, BasePaletteDLLen
    emit WhiteDL, WhiteDLLen
    call drawHero
    call panel
.endDL:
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

; Two leg IDs, two affine matrices and vertices, padding and body vertex.
; The body texture depends on the pre-move position and is selected separately.
drawHero:
    ld a,(pose)
    cp 2
    jr nc,.moving
    ld b,a
    ld l,a
    ld h,0
    jr .skin
.moving:
    cp 18
    jr nc,.stairs
    cp 10
    ld hl,(heroX)
    ld a,h
    and 3
    ld h,a
    ld a,(pose)
    cp 10
    ld a,3
    ld b,2
    jr c,.right
    ld a,7
    ld b,5
.right:
    add a,h
    ld h,a
    ld a,(walkBody)
    add a,b
    ld b,a
    jr .skin
.stairs:
    ld b,8
    ld h,1
    cp 22
    jr c,.up
    ld b,10
    inc h
.up:
    ld a,(heroY)
    ld l,a
    bit 7,a
    jr z,.pos
    neg
.pos:
    cp 86
    jr c,.skin
    inc b
.skin:
    ld a,(flags+59)
    or a
    jr z,.base
    ld a,h
    add a,11
    ld h,a
    ld a,b
    add a,12
    ld b,a
.base:
    push bc
    ld a,h
    add a,MotionBase
    ld bc,PAGE3
    out (c),a
    ld h,l
    ld l,0
    scf
    rr h
    rr l
    scf
    rr h
    rr l
    push hl
    emit LegSizeDL, LegSizeDLLen
    pop hl
    call .leg
    call .leg
    inc hl
    inc hl
    push hl
    emit BodySizeDL, BodySizeDLLen
    pop hl
    pop af
    push hl
    ld hl,HeroDL
    call descriptor
    pop hl
    ld bc,4
    ldir
    ret
.leg:
    ld a,(hl)
    inc hl
    push hl
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    ld bc,LegDL
    add hl,bc
    ld bc,8
    ldir
    pop hl
    ld bc,28
    ldir
    ret

getZoneBg:
    ld a,(street)
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    ld a,(column)
    or l
    ld l,a
    ld bc,zoneBg
    add hl,bc
    ld a,(hl)
    ret

; Each preset contains the colour and prepacked VERTEX2F positions.
; One bit per star per frame, from the original 48-bit random generator.
stars:
    push hl
    emit StarDL, StarDLLen
    pop hl
    ld a,SkyPage
    ld bc,PAGE3
    out (c),a
    ld a,(hl)
    ld (starCount),a
    inc hl
    ld b,(hl)
    inc hl
    push de
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    push hl
    ex de,hl
    ld de,(skyFrame)
    ld a,d
    and 1
    ld d,a
.offset:
    add hl,de
    djnz .offset
    push hl
    pop ix
    pop hl
    pop de
    ld bc,4
    ldir
.byte:
    ld a,(ix+0)
    inc ix
    ld b,8
.bit:
    rrca
    jr nc,.hidden
    push bc
    ld bc,4
    ldir
    pop bc
    jr .advance
.hidden:
    inc hl
    inc hl
    inc hl
    inc hl
.advance:
    ld c,a
    ld a,(starCount)
    dec a
    ld (starCount),a
    jr z,.done
    ld a,c
    djnz .bit
    jr .byte
.done:
    emit WhiteDL, WhiteDLLen
    ret
starCount: db 0

; Unity places the background centre at X*0.75 for city/forest,
; X*0.3125 for school and X*0.25 for dungeon. Camera follows X.
backdrop:
    call getZoneBg
    cp 2
    jr z,.school
    cp 3
    jr z,.dungeon
    cp 4
    jr nz,.notClub
    ld hl,skyClub
    jp stars
.notClub:
    cp 5
    jr nz,.outdoors
    ld hl,skyTheater
    call stars
    ld a,(street)
    cp 18
    ret nc
    ld hl,134
    jr .city
.outdoors:
    ld hl,skyCommon
    call stars
    ld hl,32
.city:
    ld (drawY),hl
    ld ix,City0DL
    ld iy,City1DL
    call getZoneBg
    cp 1
    jr nz,.quarter
    ld ix,Forest0DL
    ld iy,Forest1DL
.quarter:
    ld hl,(pixel)
    srl h
    rr l
    srl h
    rr l
    ld bc,256
    add hl,bc
    jr .position
.school:
    ld ix,School0DL
    ld iy,School0DL
    ld hl,(pixel)
    ld b,h
    ld c,l
    add hl,hl
    add hl,hl
    add hl,bc
    ld a,4
.divide:
    srl h
    rr l
    dec a
    jr nz,.divide
    jr .offset
.dungeon:
    ld ix,DungRed0DL
    ld iy,DungRed1DL
    ld a,(street)
    cp 23
    jr c,.red
    cp 27
    jr nc,.red
    ld ix,DungMag0DL
    ld iy,DungMag1DL
.red:
    ld hl,(pixel)
    srl h
    rr l
    srl h
    rr l
.offset:
    ld b,h
    ld c,l
    ld hl,(pixel)
    or a
    sbc hl,bc
    ld bc,256
    add hl,bc
    ld bc,0
    ld (drawY),bc
.position:
    bit 1,h
    jr z,.left
    push ix
    push iy
    pop ix
    pop iy
.left:
    ld a,h
    and 1
    ld h,a
    xor a
    sub l
    ld l,a
    ld a,0
    sbc a,h
    ld h,a
    push hl
    push ix
    pop hl
    ld bc,City0DLLen
    ldir
    pop hl
    call vertex
    ld bc,512
    add hl,bc
    push hl
    push iy
    pop hl
    ld bc,City1DLLen
    ldir
    pop hl
    jp vertex

npcs:
    ld ix,actors
    ld a,6
    ld (count),a
.again:
    ld a,(ix+2)
    or a
    ret z
    ld l,(ix+0)
    ld h,(ix+1)
    ld bc,(camera)
    or a
    sbc hl,bc
    ; Cull using the widest anchor (Alice's tail on the right or left).
    ld bc,72
    add hl,bc
    ld a,h
    and 15
    ld h,a
    ld bc,656
    or a
    sbc hl,bc
    jp nc,.skip
    ld bc,584
    add hl,bc
    push hl
    ld a,(ix+2)
    cp 12
    jr z,.karabas
    cp 9
    jr z,.fox
    cp 22
    jp z,.axe
    cp 29
    jr z,.ghost
    cp 14
    jr z,.cop
    cp 18
    jr z,.skull
    cp 21
    ld a,9
    jr z,.small
    ld a,(ix+2)
    cp 27
    ld a,10
    jr z,.small
    ld a,8
    jr .small
.cop:
    ld a,(ix+0)
    rrca
    rrca
    rrca
    rrca
    and 1
    jr .side
.skull:
    ld a,(tick)
    rrca
    rrca
    rrca
    rrca
    and 1
    add a,4
    bit 5,(ix+3)
    jr nz,.small
    add a,2
    jr .small
.side:
    bit 7,(ix+3)
    jr nz,.small
    add a,2
.small:
    push af
    emit ActorsDL, ActorsDLLen
    pop af
    ld hl,ActorDL
    call descriptor
    ld bc,304
    ld hl,-40
    jr .place
.ghost:
    ld a,32
    bit 7,(ix+3)
    jr z,.spirit
    inc a
.spirit:
    ld bc,100
    ld hl,-56
    jr .tall
.karabas:
    ld c,0
    ld hl,-56
    jr .phase
.fox:
    ld c,8
    ld hl,-72
    bit 7,(ix+3)
    jr z,.phase
    ld hl,-40
    jr .phase
.axe:
    ld c,16
    ld hl,-56
    ld a,(ix+0)
    ld b,a
    ld a,(pixel)
    sub b
    add a,48
    cp 96
    jr nc,.phase
    ld c,24
.phase:
    bit 7,(ix+3)
    jr z,.right
    set 2,c
.right:
    ld a,(ix+0)
    rrca
    rrca
    rrca
    rrca
    and 3
    add a,c
    ld bc,176
.tall:
    push bc
    push hl
    push af
    emit TallSizeDL, TallSizeDLLen
    pop af
    ld hl,TallDL
    call descriptor
    bit 7,(ix+3)
    jr z,.tallForward
    emit TallFlipDL, TallFlipDLLen
.tallForward:
    pop hl
    pop bc
.place:
    ex (sp),hl
    push de
    pop iy
    pop de
    add hl,de
    push iy
    pop de
    push hl
    ld l,(ix+7)
    ld a,l
    rla
    sbc a,a
    ld h,a
    add hl,hl
    add hl,hl
    add hl,bc
    ld (drawY),hl
    pop hl
    call worldVertex
    bit 7,(ix+3)
    jr z,.skip
    ; Reset translation after a mirrored tall actor.
    emit ResetCDL, ResetCDLLen
.skip:
    ld bc,8
    add ix,bc
    ld hl,count
    dec (hl)
    jp nz,.again
    ret

; Indexed 16-byte source, layout and nearest-neighbour scaling.
descriptor:
    ld c,a
    ld b,0
    sla c
    rl b
    sla c
    rl b
    sla c
    rl b
    sla c
    rl b
    add hl,bc
    ld bc,16
    ldir
    ret
; VERTEX2F bit 15 is the low bit of physical X. In the odd phase emit
; 2*x-1, preserving HL for the caller's advance to the next tile.
worldVertex:
    ld a,(oddPixel)
    or a
    jr z,vertex
    dec hl
    ld bc,(drawY)
    set 7,b
    call packVertex
    inc hl
    ret
vertex:
    ld bc,(drawY)
packVertex:
    ld a,c
    ld (de),a
    inc de
    ld a,b
    ld (de),a
    inc de
    ld a,l
    ld (de),a
    inc de
    ld a,h
    and #3f
    or #40
    ld (de),a
    inc de
    ret

panel:
    ld a,(mode)
    cp 3
    jp z,bagPanel
    cp 1
    jr z,.headsUp
    cp 2
    jp nz,dialogPanel
    ld hl,(message)
    ld bc,msgTheatreMusic
    or a
    sbc hl,bc
    jp nz,dialogPanel
    emit HudDL, HudDLLen
    emit MusicBoxDL, MusicBoxDLLen
    emit FontDL, FontDLLen
    ld a,32
    ld (linePitch),a
    ld hl,msgTheatreMusic
    ld bc,192
    jp lines
.headsUp:
    emit HudDL, HudDLLen
    ; HudItems / ItemIcons at (-3.25,-2.785), ControlIcons at (+1.25,-2.785).
    ld hl,708
    ld (drawY),hl
    ld a,(flags+22)
    or a
    jr z,.hudCoins
    call getZoneBg
    cp 3
    jr z,.glassOn
    emit HudGlassOffDL, HudGlassOffDLLen
    jr .glassPos
.glassOn:
    emit HudGlassOnDL, HudGlassOnDLLen
.glassPos:
    ld hl,128
    call vertex
.hudCoins:
    ld a,(coins)
    or a
    jr z,.controls
    ld (count),a
    emit HudCoinDL, HudCoinDLLen
    ld hl,32
.coinLoop:
    call vertex
    ld bc,32
    add hl,bc
    ld a,(count)
    dec a
    ld (count),a
    jr nz,.coinLoop
.controls:
    ld ix,controlState
    ld iy,controlSprites
    ld a,5
    ld (count),a
.icon:
    ld a,(ix+0)
    ld l,a
    ld h,0
    ld bc,controlColors
    add hl,bc
    ld l,(hl)
    ld h,0
    add hl,hl
    add hl,hl
    ld bc,zxColors
    add hl,bc
    ld bc,4
    ldir
    ld l,(iy+0)
    ld h,(iy+1)
    ld bc,HudFireDLLen
    ldir
    ld l,(iy+2)
    ld h,(iy+3)
    push hl
    ld l,(iy+4)
    ld h,(iy+5)
    ld (drawY),hl
    pop hl
    call vertex
    inc ix
    ld bc,6
    add iy,bc
    ld hl,count
    dec (hl)
    jr nz,.icon
    ret
controlSprites:
    ; Original arrow pivots differ after rotation. Store each X and Y.
    dw HudFireDL,320,708,HudArrUDL,352,708,HudArrDDL,382,708
    dw HudArrLDL,416,708,HudArrRDL,448,712
controlColors:
    db 0,1,1,1,1,2,2,2,3,3,3,3,4,4,4,4,5,5,5,6,6,6,6,7,7,7
zxColors:
    ; C1 modulated by opaque 4444 white gives the R8 BF control level.
    dd #04000000,#040000c1,#04c10000,#04c100c1,#0400c100,#0400c1c1,#04c1c100,#04c1c1c1

itemIcon:
    ld (drawY),bc
    push hl
    emit TileSizeDL, TileSizeDLLen
    ld a,(item)
    ld c,a
    ld b,0
    ld hl,icons
    add hl,bc
    ld a,(hl)
    ld hl,IconsDL
    call descriptor
    pop hl
    jp vertex

bagPanel:
    ld bc,518
    ld hl,224
    call itemIcon
    emit FontDL, FontDLLen
    emit YellowDL, YellowDLLen
    ld a,(item)
    add a,a
    ld c,a
    ld b,0
    ld hl,names
    add hl,bc
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld bc,648
    call lines
    emit WhiteDL, WhiteDLLen
    ld hl,msgInvHint
    ld bc,684
    jp lines
selectPanel:
    emit StartDL, StartDLLen
    emit HudDL, HudDLLen
    emit SelectItemDL, SelectItemDLLen
    emit TileSizeDL, TileSizeDLLen
    ld a,(language)
    or a
    jr nz,.english
    ld a,1
    ld hl,IconsDL
    call descriptor
    jr .none
.english:
    emit NoneEnDL, NoneEnDLLen
.none:
    ld hl,192
    ld (drawY),hl
    ld hl,400
    call vertex
    emit FontDL, FontDLLen
    emit GreenDL, GreenDLLen
    ld a,32
    ld (linePitch),a
    ld hl,msgSelectItem
    ld bc,224
    call lines
    ld hl,708
    ld (drawY),hl
    jp panel.controls
GreenDL: dd #0400ff00
GreenDLLen equ 4

introPanel:
    emit StartDL, StartDLLen
    ld hl,(message)
    ld bc,textPrologue
    or a
    sbc hl,bc
    jr z,.firstPage
    emit HudDL, HudDLLen
.firstPage:
    emit ReaderDL, ReaderDLLen
    emit InkDL, InkDLLen
    ld a,32
    ld (linePitch),a
    ld hl,(message)
    ld bc,32
    call lines
    ld a,(introOption)
    or a
    ret z
    emit IntroMenuDL, IntroMenuDLLen
    ld a,(introOption)
    dec a
    jr nz,.second
    emit IntroFirstDL, IntroFirstDLLen
    emit FontDL, FontDLLen
    emit WhiteDL, WhiteDLLen
    call .top
    emit BlackDL, BlackDLLen
    jr .bottom
.second:
    emit IntroSecondDL, IntroSecondDLLen
    emit FontDL, FontDLLen
    emit BlackDL, BlackDLLen
    call .top
    emit WhiteDL, WhiteDLLen
.bottom:
    ld hl,msgPlayChoice
    ld bc,224
    jp lines
.top:
    ld hl,msgIntroChoice
    ld bc,192
    jp lines
linePitch: db 42
BlackDL: dd #04000000
BlackDLLen equ 4
dialogPanel:
    ld bc,544
dialogAt:
    push bc
    emit FontDL, FontDLLen
    ld a,(mode)
    cp 6
    jr z,.goldDlg
    emit WhiteDL, WhiteDLLen
    jr .drawDlg
.goldDlg:
    emit YellowDL, YellowDLLen
.drawDlg:
    ld hl,(message)
    pop bc
    push bc
    call lines
    emit AquaDL, AquaDLLen
    ld hl,msgMore
    cp 253
    jr nz,.prompt
    ld hl,msgNext
.prompt:
    pop bc
    ld a,c
    add a,180
    ld c,a
    ld a,b
    adc a,0
    ld b,a
    jp lines

; Strings consist of a centring offset (in half cells), glyphs and an end byte.
lines:
    call mapText
    ld (drawY),bc
.row:
    ld a,(hl)
    or a
    ret z
    cp 253
    ret z
    inc hl
    push hl
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    ld (drawX),hl
    pop hl
.next:
    ld a,(hl)
    inc hl
    cp 255
    jr z,.cr
    cp 254
    jr z,.space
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
.space:
    push hl
    ld hl,(drawX)
    ld bc,16
    add hl,bc
    ld (drawX),hl
    pop hl
    jr .next
.cr:
    push hl
    ld hl,(drawY)
    ld a,(linePitch)
    ld c,a
    ld b,0
    add hl,bc
    ld (drawY),hl
    pop hl
    jr .row
YellowDL: dd #04ffdd33
YellowDLLen equ 4
AquaDL: dd #0400ffff
AquaDLLen equ 4
WhiteDL: dd #04ffffff
WhiteDLLen equ 4
DimDL: dd #2a000600
DimDLLen equ 4
BasePaletteDL: dd #2a000000
BasePaletteDLLen equ 4
FestiveDL: dd #04ffe8b8
FestiveDLLen equ 4
camera: dw 0
startX: dw 0
drawX: dw 0
drawY: dw 0
first: db 0
tileIndex: db 0
rowsLeft: db 0
colsLeft: db 0
count: db 0
