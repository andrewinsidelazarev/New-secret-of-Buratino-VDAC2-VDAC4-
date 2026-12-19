; Continuous sub-pixel coordinates matching Unity HeroUnit (1 tile = 256 units, 1 logical px = 4 units).
gameInit:
    xor a
    ld (mode),a
    ld (track),a
    ld (sfxPtr),a
    ld (sfxPtr+1),a
    ld a,118
    ld (titleDelay),a
    call animInit
    ret

newGame:
    xor a
    ld hl,controlState
    ld b,5
.clearHud:
    ld (hl),a
    inc hl
    djnz .clearHud
    ld (tick),a
    ld (skyFrame),a
    ld (skyFrame+1),a
    ld (speedPhase),a
    ld hl,vars
    ld (hl),a
    ld de,vars+1
    ld bc,varsEnd-vars-1
    ldir
    inc a
    ld (flags+11),a
    ld (mode),a
    ld a,11
    ld (item),a
    ld a,31
    ld (street),a
    ld a,18
    ld (column),a
    call animInit
    call enterRow
    ; Both R7 and R8 start at 18.0, half a tile west of the doorway.
    xor a
    ld (heroX),a
    call syncCell
    ld hl,textPrologue
    jp show

controlState: defs 5
controlBits: db 16,8,4,2,1
update:
    ld hl,controlState
    ld de,controlBits
    ld b,5
.updateControls:
    ld a,(de)
    ld c,a
    ld a,(held)
.readKey:
    and c
    jr z,.fade
    ld (hl),25
    jr .nextKey
.fade:
    ld a,(hl)
    or a
    jr z,.nextKey
    dec (hl)
.nextKey:
    inc hl
    inc de
    djnz .updateControls
    ld hl,tick
    inc (hl)
    ; Three-step cadence for police patrols.
    ld a,(speedPhase)
    inc a
    cp 3
    jr c,.spOk
    xor a
.spOk:
    ld (speedPhase),a
    ld hl,(skyFrame)
    inc hl
    ld (skyFrame),hl
    call animStep
    ld a,(mode)
    or a
    jr nz,.playing
    ld hl,titleDelay
    ld a,(hl)
    or a
    jr z,.titleReady
    dec (hl)
.titleReady:
    ld a,(pressed)
    and 3
    jr z,.titleExtra
    ld (hl),0
    ld a,(language)
    xor 1
    ld (language),a
.titleExtra:
    ld a,(extraPressed)
    bit 1,a
    jr z,.titleKeys
    ld a,(hasSave)
    or a
    jp nz,loadGame
.titleKeys:
    ld a,(pressed)
    bit 6,a
    jr nz,.about
    and #90
    ret z
    jp newGame
.about:
    ld a,8
    ld (track),a
    ld a,2
    call playSfx
    ld hl,textAbout
    ld (message),hl
    ld a,5
    ld (mode),a
    ret
.playing:
    cp 1
    jp z,.active
    ld hl,moveKeys
    ld (hl),0
    cp 6
    jp z,.newYear
    cp 3
    jp z,inventory
    cp 4
    jr nz,.dialogKey
    ld a,(flags+60)
    or a
    jr nz,.dialogKey
    ld a,(extraPressed)
    bit 1,a
    jr z,.dialogKey
    ld a,(hasSave)
    or a
    jp nz,loadGame
.dialogKey:
    ld a,(introOption)
    or a
    jp nz,introMenuKey
    ld a,(pressed)
    and #50
    ret z
    push af
    ld a,2
    call playSfx
    pop af
    bit 6,a
    jr nz,.done
    ld hl,(message)
    call mapText
.scan:
    ld a,(hl)
    inc hl
    or a
    jp z,lastPage
    cp 253
    jr nz,.scan
    ; Return from the PAGE3 window to the virtual address of this message.
    ld a,(message+1)
    bit 6,a
    jr nz,.pageReady
    res 6,h
.pageReady:
    ld (message),hl
    ret
.done:
    xor a
    ld (introOption),a
    ld a,(mode)
    cp 4
    jr nz,.notEnd
    ld a,(flags+60)
    or a
    jp z,gameInit
    ; Festive New Year celebration at Theatre Molniya (police departed).
    xor a
    ld (actors+2),a
    ld (direction),a
    ld (heroY),a
    ld (heroY+1),a
    ld a,31
    ld (street),a
    ld a,18
    ld (column),a
    call snapHero
    call refresh
    ld hl,msgNewYear
    ld (message),hl
    ld a,6
    ld (mode),a
    ret
.notEnd:
    cp 5
    jp nc,gameInit
    ld a,1
    ld (mode),a
    ret
.newYear:
    ; Buratino celebrates happily at Theatre Molniya; Fire/Back returns to title.
    ld a,(tick)
    rrca
    rrca
    and 7
    ld b,2
    ld hl,tick
    bit 5,(hl)
    jr z,.nyPose
    ld b,10
.nyPose:
    add a,b
    ld (pose),a
    ld a,(pressed)
    and #50
    ret z
    ld a,2
    call playSfx
    jp gameInit
.active:
    ld a,(immune)
    or a
    jr z,.chkGateClr
    dec a
    ld (immune),a
.chkGateClr:
    ld a,(held)
    and 15
    jr nz,.chkClimb
    xor a
    ld (gateLock),a
.chkClimb:
    ld a,(direction)
    cp 4
    jr nc,.motion
    ld a,(extraPressed)
    bit 0,a
    jp nz,saveGame
    bit 1,a
    jp nz,loadGame
    ld a,(pressed)
    bit 6,a
    jp nz,openBag
    bit 4,a
    jp nz,action
.motion:
    ; Unity poses the hero 30 times a second. Moving by half that step on
    ; every 59 Hz refresh keeps 4 tiles/s while the hero and the scroll
    ; move as smoothly as the patrols. Running uses the same path.
    ld a,(held)
    ld (moveKeys),a
.movement:
    ld a,(direction)
    cp 4
    jp nc,climbStep
    ; ReadyForVerticalMove (exact Unity thresholds: L < 0.55, R > 0.45, Idle 0.15..0.85).
    ld a,(heroX)
    ld c,a
    ld a,(direction)
    cp 2
    jr nz,.vNotLeft
    ld a,c
    cp 141
    jr nc,.tryHoriz
    jr .tryVert
.vNotLeft:
    cp 1
    jr nz,.vIdle
    ld a,c
    cp 116
    jr c,.tryHoriz
    jr .tryVert
.vIdle:
    ld a,c
    cp 39
    jr c,.tryHoriz
    cp 218
    jr nc,.tryHoriz
.tryVert:
    ld hl,7812
    ld (climbFraction),hl
    ld a,(moveKeys)
    bit 3,a
    jr z,.tryDown
    ld a,(exits)
    bit 3,a
    jr z,.tryDown
    ld a,8
    ld (direction),a
    call checkGate
    jp nc,tryLocked
    xor a
    ld (heroY),a
    ld (heroY+1),a
    jp climbStep
.tryDown:
    ld a,(moveKeys)
    bit 2,a
    jr z,.tryHoriz
    ld a,(exits)
    bit 2,a
    jr z,.tryHoriz
    ld a,4
    ld (direction),a
    call checkGate
    jp nc,tryLocked
    xor a
    ld (heroY),a
    ld (heroY+1),a
    jp climbStep
.tryHoriz:
    ld a,(moveKeys)
    bit 1,a
    jr z,.tryRight
    ld a,2
    ld (direction),a
    ld (facing),a
    jp moveHoriz
.tryRight:
    bit 0,a
    jr z,idle
    ld a,1
    ld (direction),a
    ld (facing),a
    jp moveHoriz
idle:
    xor a
    ld (direction),a
    call setIdle
    jp patrol

setIdle:
    ld a,(facing)
    cp 2
    ld a,0
    jr nz,.store
    ld a,1
.store:
    ld (pose),a
    ret

; Units per 1344 x 806 refresh at 64 MHz, exact in 1/15625 units:
; 4 tiles/s = 17 + 5191/15625, running 8 tiles/s = 34 + 10382/15625.
; heroX + (fraction - 7812.5) / 15625 is the true position, so heroX is
; rounded. Moving left subtracts from the fraction: walking out and back
; restores the camera exactly.
getDx:
    ld a,(moveKeys)
    bit 5,a
    ld a,17
    ld de,5191
    jr z,.speed
    ld a,34
    ld de,10382
.speed:
    ld b,a
    ld a,(direction)
    cp 2
    ld a,b
    ld hl,(fraction)
    jr z,.left
    add hl,de
    ld de,-15625
    add hl,de
    jr c,.carry
    ld de,15625
    add hl,de
    jr .save
.carry:
    inc a
    jr .save
.left:
    or a
    sbc hl,de
    jr nc,.save
    ld de,15625
    add hl,de
    inc a
.save:
    ld (fraction),hl
    ret

; Climbing 2 tiles/s = 8 + 10408/15625 units, running 17 + 5191/15625.
; A separate fraction keeps the horizontal rounding steady on ladders.
getDy:
    ld a,(moveKeys)
    bit 5,a
    ld a,8
    ld de,10408
    jr z,.speed
    ld a,17
    ld de,5191
.speed:
    ld hl,(climbFraction)
    add hl,de
    ld de,-15625
    add hl,de
    jr c,.carry
    ld de,15625
    add hl,de
    jr .save
.carry:
    inc a
.save:
    ld (climbFraction),hl
    ret

moveHoriz:
    ld a,BodyPage
    ld bc,PAGE3
    out (c),a
    ld hl,(heroX)
    set 6,h
    set 7,h
    ld a,(hl)
    ld (walkBody),a
    call getDx
    ld e,a
    ld d,0
    ld hl,(heroX)
    ld a,(direction)
    cp 1
    jr nz,.goLeft
    add hl,de
    ld a,h
    and #3f
    ld h,a
    push hl
    ld de,128
    add hl,de
    ld a,h
    and #3f
    jr .checkAhead
.goLeft:
    or a
    sbc hl,de
    ld a,h
    and #3f
    ld h,a
    push hl
    ld de,128
    or a
    sbc hl,de
    ld a,h
    and #3f
.checkAhead:
    ld hl,column
    cp (hl)
    jr z,.commit
    ld a,(exits)
    ld hl,direction
    and (hl)
    jr z,.wallStop
    call checkGate
    jr nc,.gateStop
.commit:
    pop hl
    ld (heroX),hl
    ld a,h
    ld (column),a
    call syncCell
    ld a,(direction)
    cp 2
    jr z,.poseLeft
    ld a,(heroX)
    rlca
    rlca
    rlca
    and 7
    add a,2
    ld (pose),a
    jp patrol
.poseLeft:
    ld a,(heroX)
    neg
    rlca
    rlca
    rlca
    and 7
    add a,10
    ld (pose),a
    jp patrol
.wallStop:
    pop hl
    call snapHero
    xor a
    ld (direction),a
    call setIdle
    jp patrol
.gateStop:
    pop hl
    call snapHero
    xor a
    ld (direction),a
    call setIdle
    jp tryLocked

tryLocked:
    xor a
    ld (direction),a
    ld a,(gateLock)
    or a
    jp nz,patrol
    inc a
    ld (gateLock),a
    jp locked

climbStep:
    ; Approach the centre while climbing: ~9 units per Unity pose, so 5 per
    ; refresh at walking speed and 9 when running.
    ld a,(moveKeys)
    and 32
    ld b,5
    jr z,.center
    ld b,9
.center:
    ld a,(heroX)
    cp 128
    jr z,.centered
    jr c,.addCenter
    sub b
    cp 128
    jr nc,.storeCenter
    ld a,128
    jr .storeCenter
.addCenter:
    add a,b
    cp 128
    jr c,.storeCenter
    ld a,128
.storeCenter:
    ld (heroX),a
    call syncCell
.centered:
    call getDy
    ld e,a
    ld d,0
    ld hl,(heroY)
    ld a,(direction)
    cp 8
    jr nz,.climbDown
    bit 7,h
    jr nz,.upNeg
    add hl,de
    ld (heroY),hl
    ld a,h
    or a
    jr nz,.upSwitch
    ld a,l
    cp 128
    jr c,.climbPose
.upSwitch:
    call stepStreet
    ld hl,-128
    ld (heroY),hl
    jr .climbPose
.upNeg:
    add hl,de
    bit 7,h
    jr nz,.storeUpY
    xor a
    ld (heroY),a
    ld (heroY+1),a
    ld (direction),a
    call setIdle
    jp patrol
.storeUpY:
    ld (heroY),hl
    jr .climbPose
.climbDown:
    ld a,h
    or l
    jr z,.downNeg
    bit 7,h
    jr nz,.downNeg
    or a
    sbc hl,de
    bit 7,h
    jr nz,.downDone
    ld a,h
    or l
    jr z,.downDone
    ld (heroY),hl
    jr .climbPose
.downDone:
    xor a
    ld (heroY),a
    ld (heroY+1),a
    ld (direction),a
    call setIdle
    jp patrol
.downNeg:
    or a
    sbc hl,de
    ld (heroY),hl
    ; Check if hl <= -128 (i.e. hl + 128 <= 0).
    ld de,128
    add hl,de
    bit 7,h
    jr nz,.downSwitch
    ld a,h
    or l
    jr nz,.climbPose
.downSwitch:
    call stepStreet
    ld hl,128
    ld (heroY),hl
.climbPose:
    ld a,(heroY)
    rrca
    rrca
    rrca
    rrca
    and 3
    ld b,18
    ld hl,direction
    bit 3,(hl)
    jr nz,.cpStore
    ld b,22
.cpStore:
    add a,b
    ld (pose),a
    jp patrol

stepStreet:
    ld a,(direction)
    ld c,a
    add a,a
    add a,a
    ld b,a
    ld a,(exits)
    and b
    jr z,.normal
    ld a,(street)
    xor 16
    jr .change
.normal:
    ld a,(street)
    and 16
    ld b,a
    ld a,(street)
    bit 3,c
    jr nz,.north
    inc a
    jr .wrap
.north:
    dec a
.wrap:
    and 15
    or b
.change:
    ld (street),a
    jp enterRowKeepX

; Carry = passage available.
checkGate:
    ld hl,barriers
.next:
    ld a,(hl)
    cp 255
    jr z,.yes
    ld a,(street)
    cp (hl)
    jr nz,.skip
    inc hl
    ld a,(column)
    cp (hl)
    jr nz,.skip3
    inc hl
    ld a,(direction)
    cp (hl)
    jr nz,.skip2
    inc hl
    ld l,(hl)
    ld h,high flags
    ld a,(hl)
    or a
    ret z
.yes:
    scf
    ret
.skip:
    inc hl
.skip3:
    inc hl
.skip2:
    inc hl
    inc hl
    jr .next

snapHero:
    ld a,(column)
    ld h,a
    ld l,128
    ld (heroX),hl
    ld hl,7812
    ld (fraction),hl
    ld (climbFraction),hl
    xor a
    ld (heroY),a
    ld (heroY+1),a
syncCell:
    ; Round only at the physical pixel grid. The odd pixel is applied
    ; to the world vertices, never to the fixed player or panel.
    ; heroX is already rounded; +1 when the true position is at or past
    ; it gives (true + 1) / 2 rounded down, the nearest physical pixel.
    ld de,(fraction)
    ld hl,-7813
    add hl,de
    ld hl,(heroX)
    jr nc,.floor
    inc hl
.floor:
    ld a,l
    and 2
    ld (oddPixel),a
    srl h
    rr l
    srl h
    rr l
    res 4,h
    ld (pixel),hl
    ld a,(street)
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    ld de,nav
    add hl,de
    ld a,(column)
    or l
    ld l,a
    ld a,(hl)
    ld (exits),a
    ret

atCell:
    ld a,(heroX+1)
    ld hl,column
    cp (hl)
    jr z,syncCell
    jr snapHero

enterRow:
    xor a
    ld (direction),a
    call snapHero
enterRowKeepX:
    ld a,35
    ld (immune),a
    ld a,(street)
    ld e,a
    ld d,0
    ld hl,zoneMusic
    add hl,de
    ld a,(hl)
    ld (track),a
    ld hl,spawns
    ld ix,actors
    ld b,6
.scan:
    ld a,(hl)
    cp 255
    jp z,.end
    ld a,(street)
    cp (hl)
    inc hl
    jp nz,.skip
    push hl
    ld de,5
    add hl,de
    ld a,(hl)
    pop hl
    or a
    jr z,.load
    ld e,a
    ld d,high flags
    ld a,(de)
    or a
    jr z,.skip
    ld a,e
    cp 17
    jr nz,.load
    ld a,(flags+28)
    or a
    jr nz,.skip
.load:
    ld a,(hl)
    ld (ix+0),a
    ld (ix+4),a
    inc hl
    ld a,(hl)
    ld (ix+1),a
    ld (ix+5),a
    inc hl
    ld a,(hl)
    ld (ix+2),a
    inc hl
    ld a,(hl)
    ld (ix+3),a
    inc hl
    ld a,(hl)
    ld (ix+6),a
    inc hl
    inc hl
    ld (ix+7),0
    ; Theatre guards start near the left end, not at the centre of their
    ; routes. The two ranges in CreateHeroesForLayerAndRow end at X=18.
    ld a,(street)
    cp 31
    jr nz,.checkOrbit
    ld a,(flags+28)
    or a
    jr nz,.ready
    ld (ix+5),4
    ld (ix+4),0
    ld (ix+6),8
    ld a,(ix+0)
    cp #d0
    jr nz,.ready
    ld (ix+4),32
    ld (ix+6),6
    jr .ready
.checkOrbit:
    ld a,(ix+2)
    cp 18
    jr nz,.ready
    ld a,(ix+6)
    ld (ix+7),a
.ready:
    ld de,8
    add ix,de
    dec b
    jp nz,.scan
    jr refresh
.skip:
    ld de,6
    add hl,de
    jp .scan
.end:
    ld (ix+2),0
refresh:
    ld a,(street)
    add a,high maps
    ld h,a
    ld l,0
    ld de,rowBuf
    ld bc,256
    ldir
    ld hl,replacements
.loop:
    ld a,(hl)
    or a
    jr z,.done
    ld c,0
    bit 7,a
    jr z,.positive
    inc c
    and 63
.positive:
    ld e,a
    ld d,high flags
    ld a,(de)
    xor c
    inc hl
    jr z,.skip
    ld a,(street)
    cp (hl)
    jr nz,.skip
    inc hl
    ld e,(hl)
    ld d,high rowBuf
    inc hl
    ld a,(hl)
    ld (de),a
    inc hl
    jr .loop
.skip:
    inc hl
    inc hl
    inc hl
    jr .loop
.done:
    jp atCell

locked:
    xor a
    ld (direction),a
    ld a,3
    call playSfx
    ld hl,msgBlocked
    jp show
action:
    ld hl,0
    ld (hintMsg),hl
    ld ix,events
.search:
    ld a,(ix+0)
    cp 255
    jr z,.noReward
    ld a,(street)
    cp (ix+0)
    jr nz,.next
    ld a,(column)
    cp (ix+1)
    jr nz,.next
    ld h,high flags
    ld l,(ix+2)
    ld a,(hl)
    or a
    jr nz,.next
    ld l,(ix+3)
    call requirement
    jr z,.saveHint
    ld l,(ix+4)
    call requirement
    jr z,.saveHint
    ld a,(ix+2)
    jp reward
.saveHint:
    ld hl,(hintMsg)
    ld a,h
    or l
    jr nz,.next
    ld l,(ix+7)
    ld h,(ix+8)
    ld (hintMsg),hl
.next:
    ld de,9
    add ix,de
    jr .search
.noReward:
    ; Selected item interactions at specific locations (62, 107, 80, 104, 105).
    ld ix,itemSpots
.sloop:
    ld a,(ix+0)
    cp 255
    jr z,.tryItemTile
    ld c,a
    ld a,(item)
    cp c
    jr nz,.snext
    ld a,(street)
    cp (ix+1)
    jr nz,.snext
    ld a,(column)
    cp (ix+2)
    jr nz,.snext
    ld h,high flags
    ld l,(ix+3)
    call requirement
    jr z,.snext
    ld a,2
    call playSfx
    ld l,(ix+4)
    ld h,(ix+5)
    jp show
.snext:
    ld de,6
    add ix,de
    jr .sloop
.tryItemTile:
    ; Selected item interactions on matching tiles (83, 78, 82 on fountains).
    ld ix,itemTiles
.itloop:
    ld a,(ix+0)
    cp 255
    jr z,.tryHint
    ld c,a
    ld a,(item)
    cp c
    jr nz,.itnext
    ld c,(ix+1)
    ld a,(column)
    ld l,a
    ld h,high rowBuf
    ld b,4
.itrow:
    ld a,(hl)
    cp c
    jr z,.itfound
    ld a,l
    add a,64
    ld l,a
    djnz .itrow
.itnext:
    ld de,4
    add ix,de
    jr .itloop
.itfound:
    ld a,2
    call playSfx
    ld l,(ix+2)
    ld h,(ix+3)
    jp show
.tryHint:
    ld hl,(hintMsg)
    ld a,h
    or l
    jr nz,.hintShow
    call findTileHint
    jr nc,.help
    ld a,c
    cp 28
    jr nz,.tshow
    ld a,8
    ld (track),a
.tshow:
    push hl
    ld a,2
    call playSfx
    pop hl
    jr show
.hintShow:
    push hl
    ld a,2
    call playSfx
    pop hl
    jr show
.help:
    ld a,1
    jp beginBag
show:
    ld (message),hl
    ld a,2
    ld (mode),a
    ret

; Carry set if a tile at (column) matches tileHints. Returns C = tile, HL = message. Preserves DE.
findTileHint:
    ld ix,tileHints
.tloop:
    ld a,(ix+0)
    cp 255
    jr z,.none
    ld c,a
    ld a,(column)
    ld l,a
    ld h,high rowBuf
    ld b,4
.trow:
    ld a,(hl)
    cp c
    jr z,.found
    ld a,l
    add a,64
    ld l,a
    djnz .trow
    inc ix
    inc ix
    inc ix
    jr .tloop
.found:
    ld l,(ix+1)
    ld h,(ix+2)
    scf
    ret
.none:
    or a
    ret
requirement:
    ld a,l
    or a
    jr nz,.test
    inc a
    ret
.test:
    ld a,(hl)
    or a
    ret

reward:
    ld h,high flags
    ld l,a
    ld (hl),1
    cp 17
    jr nz,.chkCoins
    ld l,27
    ld (hl),1
.chkCoins:
    cp 18
    jr nz,.chkSpend
    ld l,46
    ld (hl),1
    ld a,3
    ld (coins),a
    ld a,18
    jr .chkTape
.chkSpend:
    cp 23
    jr z,.spend
    cp 37
    jr z,.spend
    cp 12
    jr nz,.chkTape
.spend:
    push af
    ld a,(coins)
    or a
    jr z,.spendDone
    dec a
    ld (coins),a
    jr nz,.spendDone
    xor a
    ld (flags+46),a
.spendDone:
    pop af
.chkTape:
    cp 55
    jr nz,.ordinary
    ld a,9
    ld (track),a
    ld a,55
.ordinary:
    cp 60
    jp z,.win
    ld e,a
    ld d,0
    ld hl,icons
    add hl,de
    ; Hidden state flags above the inventory range have no picture.
    cp 51
    jr nc,.got
    ld a,(hl)
    cp 255
    jr z,.got
    ld a,e
    ld (item),a
.got:
    push de
    ld l,(ix+5)
    ld h,(ix+6)
    call show
    ld a,1
    call playSfx
    call refresh
    call selectItem
    pop de
    ld a,e
    ; Auto-checkpoint on major milestones unless a manual save exists.
    ld hl,hasSave
    bit 1,(hl)
    ret nz
    cp 17
    jp z,saveQuiet
    cp 18
    jp z,saveQuiet
    cp 50
    jp z,saveQuiet
    cp 15
    jp z,saveQuiet
    cp 54
    jp z,saveQuiet
    cp 28
    jp z,saveQuiet
    ret
.win:
    ld a,6
    ld (track),a
    ld a,5
    call playSfx
    ld l,(ix+5)
    ld h,(ix+6)
finish:
    ld (message),hl
    ld a,4
    ld (mode),a
    ret

saveQuiet:
    ld a,(street)
    ld (saveBuf+0),a
    ld a,(column)
    ld (saveBuf+1),a
    ld a,(facing)
    ld (saveBuf+2),a
    ld a,(item)
    ld (saveBuf+3),a
    ld a,(coins)
    ld (saveBuf+4),a
    ld a,(deaths)
    ld (saveBuf+5),a
    ld hl,flags
    ld de,saveBuf+6
    ld bc,64
    ldir
    ld a,(hasSave)
    or 1
    ld (hasSave),a
    ret

saveGame:
    call saveQuiet
    ld a,2
    ld (hasSave),a
    ld a,1
    call playSfx
    ld hl,msgSaved
    jp show

loadGame:
    ld a,(hasSave)
    or a
    jr nz,.doLoad
    ld a,3
    call playSfx
    ld hl,msgNoSave
    jp show
.doLoad:
    ld a,(saveBuf+0)
    ld (street),a
    ld a,(saveBuf+1)
    ld (column),a
    ld a,(saveBuf+2)
    ld (facing),a
    ld a,(saveBuf+3)
    ld (item),a
    ld a,(saveBuf+4)
    ld (coins),a
    ld a,(saveBuf+5)
    ld (deaths),a
    ld hl,saveBuf+6
    ld de,flags
    ld bc,64
    ldir
    xor a
    ld (direction),a
    ld (gateLock),a
    call setIdle
    call enterRow
    call selectItem
    ld a,2
    call playSfx
    ld hl,msgLoaded
    jp show

openBag:
    xor a
beginBag:
    ld (usePrompt),a
    ld a,2
    call playSfx
    ld a,3
    ld (mode),a
    jp selectItem
inventory:
    ld a,(pressed)
    and #50
    jr nz,.close
    ld a,(pressed)
    and 15
    ret z
    ld c,a
    ld a,(usePrompt)
    or a
    jr z,.browse
    xor a
    ld (usePrompt),a
    ret
.browse:
    ld a,c
    push af
    ld a,2
    call playSfx
    pop af
    ld b,1
    and 10
    jr z,cycle
    ld b,255
    jr cycle
.close:
    ld a,2
    call playSfx
    ld a,1
    ld (mode),a
    ret
selectItem:
    ld b,0
cycle:
    ld a,(item)
    add a,b
    cp 51
    jr c,.low
    ld a,1
.low:
    or a
    jr nz,.check
    ld a,50
.check:
    ld (item),a
    ld e,a
    ld d,0
    ld hl,icons
    add hl,de
    ld a,b
    or a
    jr nz,.keep
    inc b
.keep:
    ld a,(hl)
    cp 255
    jr z,cycle
    ld h,high flags
    ld l,e
    ld a,(hl)
    or a
    jr z,cycle
    ld hl,consumed
.test:
    ld a,(hl)
    or a
    ret z
    cp e
    inc hl
    jr nz,.next
    ld a,(hl)
    ld c,l
    push hl
    ld l,a
    ld h,high flags
    ld a,(hl)
    pop hl
    or a
    jr nz,cycle
.next:
    inc hl
    jr .test
consumed:
    db 26,17,27,16,9,10,20,21,21,42,23,52,24,54,15,54,29,55,31,57
    db 12,14,14,41,17,28,19,28,50,12,16,40,0

; Exact Unity 27-tile multi-frame animation state machine (curAnimTile[256]).
animInit:
    ld hl,curAnimTile
    ld de,curAnimTile+1
    ld bc,255
    ld (hl),255
    ldir
    ld ix,animDefs
    ld iy,animState
.initLoop:
    ld a,(ix+0)
    cp 255
    ret z
    ld c,a
    ld b,(ix+1)
    ld a,(ix+2)
    ld h,high curAnimTile
    ld l,c
    ld (hl),a
    ld (iy+2),0
    ld (iy+3),low 8462
    ld (iy+4),high 8462
    inc ix
    inc ix
    call animDuration
    ld de,5
.skipFrames:
    add ix,de
    djnz .skipFrames
    add iy,de
    jr .initLoop

; Accumulate the fractional frame remainder, in 1/8463 frame units.
; This rounds absolute transition times up, not each interval separately.
animDuration:
    ld l,(iy+3)
    ld h,(iy+4)
    ld e,(ix+3)
    ld d,(ix+4)
    add hl,de
    ld de,-8463
    add hl,de
    jr c,.extra
    ld de,8463
    add hl,de
    or a
.extra:
    ld (iy+3),l
    ld (iy+4),h
    ld l,(ix+1)
    ld h,(ix+2)
    jr nc,.store
    inc hl
.store:
    ld (iy+0),l
    ld (iy+1),h
    ret

animStep:
    ld ix,animDefs
    ld iy,animState
.stepLoop:
    ld a,(ix+0)
    cp 255
    ret z
    ld l,(iy+0)
    ld h,(iy+1)
    dec hl
    ld (iy+0),l
    ld (iy+1),h
    ld a,h
    or l
    jr nz,.advanceDef
    ; Advance frame index mod count.
    ld a,(iy+2)
    inc a
    cp (ix+1)
    jr c,.idxOk
    xor a
.idxOk:
    ld (iy+2),a
    ; Each animation entry occupies five bytes.
    ld e,a
    add a,a
    add a,a
    add a,e
    add a,2
    ld e,a
    ld d,0
    push ix
    add ix,de
    ld a,(ix+0)
    call animDuration
    pop ix
    ld l,(ix+0)
    ld h,high curAnimTile
    ld (hl),a
.advanceDef:
    ld b,(ix+1)
    inc ix
    inc ix
    ld de,5
.advSkip:
    add ix,de
    djnz .advSkip
    add iy,de
    jr .stepLoop

; 64-entry signed sine table, amplitude 64 (cos = sin[(i+16)&63]).
sin64:
    db 0,6,12,19,24,30,36,41,45,49,53,56,59,61,63,64
    db 64,64,63,61,59,56,53,49,45,41,36,30,24,19,12,6
    db 0,-6,-12,-19,-24,-30,-36,-41,-45,-49,-53,-56,-59,-61,-63,-64
    db -64,-64,-63,-61,-59,-56,-53,-49,-45,-41,-36,-30,-24,-19,-12,-6

; Patrol up to six actors per street with Unity speeds, trajectories, and hitboxes.
patrol:
    ld ix,actors
    ld b,6
.loop:
    ld a,(ix+2)
    or a
    ret z
    cp 18
    jp z,.moveGhost
    cp 21
    jp z,.moveSpider
    cp 27
    jp z,.moveSkel
    ; Ground patrol (Police 4.0 t/s, Karabas 3.4 t/s, Fox 2.4 t/s, Duremar 3.0 t/s).
    ld a,(ix+3)
    ld e,a
    ; Speed fine-tuning: Police (+1 on speedPhase==2 -> 4.33 px/f = 4.0 t/s);
    ; Karabas/Fox skip movement every 6th tick to match 3.4 / 2.4 t/s.
    ld a,(ix+2)
    cp 14
    jr nz,.chkSlow
    ld a,(speedPhase)
    cp 2
    jr nz,.applyVx
    ld a,e
    bit 7,a
    jr nz,.polNeg
    inc e
    jr .applyVx
.polNeg:
    dec e
    jr .applyVx
.chkSlow:
    cp 12
    jr z,.slow6
    cp 9
    jr nz,.applyVx
.slow6:
    ld a,(tick)
    and 7
    cp 7
    jr nz,.applyVx
    ld e,0
.applyVx:
    ld a,e
    add a,a
    sbc a,a
    ld d,a
    ld l,(ix+0)
    ld h,(ix+1)
    add hl,de
    ld (ix+0),l
    ld (ix+1),h
    ; Bounce at +- (halfRange16 * 16) around origX.
    push hl
    ld e,(ix+4)
    ld d,(ix+5)
    or a
    sbc hl,de
    ; Compute abs(hl) -> hl, range = halfRange16 * 16 in de.
    bit 7,h
    jr z,.posDiff
    xor a
    sub l
    ld l,a
    sbc a,a
    sub h
    ld h,a
.posDiff:
    ld e,(ix+6)
    ld d,0
    sla e
    rl d
    sla e
    rl d
    sla e
    rl d
    sla e
    rl d
    or a
    sbc hl,de
    jr c,.groundDone
    ld a,(ix+3)
    neg
    ld (ix+3),a
.groundDone:
    pop hl
    jp .proximity

.moveGhost:
    ; Flying skull/ghost orbits (origX + 2*cos(p), -64 + sin(p)) at ~1.9 rad/s.
    ld a,(tick)
    and 3
    jr nz,.ghostCalc
    inc (ix+3)
.ghostCalc:
    ld a,(ix+3)
    and 63
    ld e,a
    ld d,0
    ld hl,sin64
    add hl,de
    ld a,(hl)
    ; Centre from the map, in two-pixel units. Keep the orbit clear of int8 wrap.
    sra a
    add a,(ix+6)
    ld (ix+7),a
    ld a,(ix+3)
    add a,16
    and 63
    ld e,a
    ld hl,sin64
    add hl,de
    ld a,(hl)
    ld l,a
    add a,a
    sbc a,a
    ld h,a
    add hl,hl
    ld e,(ix+4)
    ld d,(ix+5)
    add hl,de
    ld a,h
    and 15
    ld h,a
    ld (ix+0),l
    ld (ix+1),h
    jp .proximity

.moveSpider:
    ; Spider drops from ceiling (-112..0) and pulls back up smoothly.
    ld a,(tick)
    and 1
    jr nz,.spCalc
    inc (ix+3)
.spCalc:
    ld a,(ix+3)
    and 63
    ld e,a
    ld d,0
    ld hl,sin64
    add hl,de
    ld a,(hl)
    sub 64
    sra a
    ld (ix+7),a
    ld l,(ix+0)
    ld h,(ix+1)
    jp .proximity

.moveSkel:
    ; Jumping skeleton leaps parabolically (0..-64..0).
    ld a,(tick)
    and 1
    jr nz,.skCalc
    inc (ix+3)
.skCalc:
    ld a,(ix+3)
    and 31
    ld e,a
    ld d,0
    ld hl,sin64
    add hl,de
    ld a,(hl)
    neg
    sra a
    ld (ix+7),a
    ld l,(ix+0)
    ld h,(ix+1)

.proximity:
    ld a,(immune)
    or a
    jp nz,.next
    ; Climbing vertically avoids enemies (exact Unity CheckIntersectionOfGroundObject).
    ld a,(direction)
    cp 4
    jp nc,.next
    ; Vertical check for airborne/vertical enemies (actorY < -22 -> safely above head).
    ld a,(ix+7)
    bit 7,a
    jr z,.chkX
    cp 256-22
    jp c,.next
.chkX:
    ld de,(pixel)
    or a
    sbc hl,de
    ld a,(ix+2)
    cp 22
    ld de,36
    jr z,.hbSet
    ld de,44
.hbSet:
    add hl,de
    ld a,h
    and 15
    jp nz,.next
    ld a,e
    add a,a
    cp l
    jp c,.next
    ld a,(ix+2)
    cp 14
    jp z,.cop
    cp 12
    jp z,.karabas
    cp 9
    jp z,.fox
    cp 29
    jp z,.spirit
    cp 22
    jr z,.axe
    cp 18
    jr z,.skull
    cp 21
    jr z,.spider
    cp 27
    jr z,.skel
    ld a,18
    ld e,25
    call warp
    ld a,4
    call playSfx
    ld hl,textTrap
.hit:
    ld a,150
    ld (immune),a
    jp show
.next:
    ld de,8
    add ix,de
    dec b
    jp nz,.loop
    ret
.axe:
    ld a,4
    ld e,24
    call warp
    ld a,4
    call playSfx
    ld hl,deaths
    inc (hl)
    bit 0,(hl)
    ld hl,textAxe
    jr nz,.axeGo
    ld hl,textAxe2
.axeGo:
    jp .hit
.skull:
    ld a,8
    ld e,21
    call warp
    ld a,4
    call playSfx
    ld hl,deaths
    inc (hl)
    ld a,(hl)
    cp 3
    ld hl,textDeath
    jr c,.skullGo
    ld hl,textDeath2
.skullGo:
    jp .hit
.spider:
    ld a,18
    ld e,25
    call warp
    ld a,4
    call playSfx
    ld hl,textSpider
    jp .hit
.skel:
    ld a,8
    ld e,21
    call warp
    ld a,4
    call playSfx
    ld hl,textSkel
    jp .hit
.spirit:
    ld a,2
    call playSfx
    ld hl,textSpirit
    jp .hit
.cop:
    ld a,(street)
    cp 31
    jr z,.final
    ld a,(flags+26)
    or a
    jp z,.next
    ld a,(flags+17)
    or a
    jp nz,.next
    ld a,13
    ld e,52
    call warp
    ld a,2
    call playSfx
    ld hl,textCourt
    jp .hit
.final:
    ld a,(flags+28)
    or a
    jr nz,.winCop
    ld a,(flags+17)
    or a
    jp z,.next
    ld a,1
    ld e,37
    call warp
    ld a,3
    call playSfx
    ld hl,textBan
    jp .hit
.winCop:
    ld a,1
    ld (flags+60),a
    ld a,6
    ld (track),a
    ld a,5
    call playSfx
    ld hl,textClosing
    jp finish
.karabas:
    ld a,(flags+15)
    or a
    jr z,.karabasMap
    ld a,(flags+54)
    or a
    jp nz,.next
    ld a,4
    call playSfx
    ld hl,textLossCash
    jp finish
.karabasMap:
    ld a,(flags+18)
    or a
    jp z,.next
    ld a,4
    call playSfx
    ld hl,textLoss
    jp finish
.fox:
    ld a,(flags+54)
    or a
    jp nz,.next
    ld a,(flags+15)
    or a
    jr z,.aliceNo
    ld a,1
    ld (flags+54),a
    call refresh
    call selectItem
    ld a,1
    call playSfx
    ld hl,textRescue
    jp .hit
.aliceNo:
    ld a,29
    ld e,25
    call warp
    ld a,3
    call playSfx
    ld hl,textAliceNo
    jp .hit
warp:
    ld (street),a
    ld a,e
    ld (column),a
    xor a
    ld (pose),a
    ld (direction),a
    jp enterRow

; Carry means the current page is in one of the five introduction screens.
isIntro:
    ld hl,(message)
    ld bc,textPrologue
    or a
    sbc hl,bc
    ld bc,PrologueEnd-textPrologue
    or a
    sbc hl,bc
    ret
lastPage:
    call isIntro
    jp nc,update.done
    ld a,1
    ld (introOption),a
    ret
introMenuKey:
    ld a,(pressed)
    bit 6,a
    jp nz,update.done
    bit 4,a
    jr nz,.accept
    and 12
    ret z
    ld a,(introOption)
    xor 3
    ld (introOption),a
    ret
.accept:
    ld a,(introOption)
    ld hl,textPrologue
    dec a
    jr z,.selected
    ld hl,msgTheatreMusic
.selected:
    ld (message),hl
    xor a
    ld (introOption),a
    ret

; Virtual text offsets #8000..#BFFF and #C000..#FFFF. Keep BC and DE.
mapText:
    push bc
    ld a,(language)
    bit 6,h
    jr nz,.second
    or a
    ld a,DialogPage
    jr z,.map
    ld a,DialogMorePage
    jr .map
.second:
    add a,DialogMorePage+1
.map:
    set 6,h
    ld bc,PAGE3
    out (c),a
    pop bc
    ret

language: db 0
titleDelay: db 0
skyFrame: dw 0
tick: db 0
speedPhase: db 0
mode: db 0
vars:
street: db 0
column: db 0
direction: db 0
facing: db 0
heroX: dw 0
fraction: dw 7812
heroY: dw 0
pixel: dw 0
exits: db 0
pose: db 0
walkBody: db 0
moveKeys: db 0
climbFraction: dw 7812
oddPixel: db 0
gateLock: db 0
immune: db 0
item: db 0
coins: db 0
deaths: db 0
hintMsg: dw 0
message: dw 0
introOption: db 0
usePrompt: db 0
actors: defs 48
    align 256
flags: defs 64
varsEnd:
hasSave: db 0
saveBuf: defs 70
animState: defs AnimCount*5
    align 256
curAnimTile: defs 256
    align 256
rowBuf: defs 256
