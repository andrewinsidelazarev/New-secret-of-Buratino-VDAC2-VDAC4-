    DEVICE ZXSPECTRUM4096
    define MAPPING_REGISTERS
TSLibPage equ #00
    include "../Build/layout.inc"
InterruptVA equ #4000
ResolutionWidthPtr equ #41f3
ResolutionHeightPtr equ #41f5
    include "TSConf.inc"
    include "Memory/Include.inc"
    include "Cache/Macro.inc"
    include "Video/Macro.inc"
    include "INT/Macro.inc"
    include "System/Macro.inc"
    include "FT/DL  Macro.inc"
    include "FT/812 Macro.inc"
    org #5000
    jp start
    include "FT/81x Const.inc"
    module FT
    include "FT/812 Func.asm"
    endmodule
start:
    di
    ld sp,#4fff
    FMapAddrInit
    System_Setting SYS_ZCLK14 | SYS_CACHEEN
    Cache_Setting EN_0000 | EN_4000 | EN_8000
    SetPage0 #00
    SetPage1 #05
    SetPage2 #06
    Video_Setting VID_NOGFX
    ld hl,frameIrq
    ld (InterruptVA+INT_VEC_FRAME),hl
    ld a,high InterruptVA
    ld i,a
    im 2
    INT_Setting INT_MSK_FRAME
    ei
    FT_BOOT_UP
    FT_CMD_RESET
    FT_RESOLUTION VM_1024_768_59Hz,ResolutionWidthPtr
    ld hl,black
    ld bc,8
    ld de,0
    call FT.WriteDL
    FT_WR_REG8 FT_REG_DLSWAP,FT_DLSWAP_FRAME
    ; Assert M_SEL (VID_FT812) before FT_DELAY 25 (500 ms) so VDAC4's Tang Slot 1
    ; SWITCH_IDLE_MS (500 ms while M_SEL=0) cannot drop back to Slot 0 and reset FT812.
    Video_Setting VID_FT812 | VID_NOGFX
    FT_DELAY 25
    di
    INT_Setting 0
    xor a
    ld bc,FMADDR
    out (c),a
upload:
    xor a
    ld de,0
    ld b,VideoPages
.next:
    push bc
    push af
    ld a,VideoPages+VideoBase
    sub b
    ld bc,PAGE3
    out (c),a
    pop af
    ld hl,#c000
    ld bc,#4000
    call FT.WriteMem
    pop bc
    djnz .next
ready:
    call soundInit
    call inputInit
    call gameInit
loop:
    FT_RD_REG8 FT_REG_DLSWAP
    or a
    jr nz,loop
    ld hl,hudT0
    call hudStamp
    call scan
    call update
    ld hl,hudT1
    call hudStamp
    call sound
    ld hl,hudT2
    call hudStamp
    call render
    ld hl,hudT3
    call hudStamp
    call hudDraw
    ld hl,dl
    ex de,hl
    or a
    sbc hl,de
    ld b,h
    ld c,l
    ex de,hl
    ld de,0
    call FT.WriteDL
    FT_WR_REG8 FT_REG_DLSWAP,FT_DLSWAP_FRAME
    call hudAccount
    jp loop
frameIrq:
    ei
    reti
black: dd #26000007,0
dl equ #4200
    include "input.asm"
    include "game.asm"
    include "sound.asm"
    include "gs.asm"
    include "render.asm"
    include "hud.asm"
CodeEnd:
    display "End of code: ",/h,CodeEnd
    assert CodeEnd <= #8000
    savebin "Build/core.bin",#5000,CodeEnd-#5000
    org #8000
maps:
    incbin "../assets/maps/BU2_L0.bin"
    incbin "../assets/maps/BU2_L1.bin"
    include "../Build/video.inc"
DataEnd:
    display "End of data: ",/h,DataEnd
    assert DataEnd <= #c000
    savebin "Build/data.bin",#8000,DataEnd-#8000
    org #0800
    include "../Build/world.inc"
    include "../Build/video_ui.inc"
WorldEnd:
    display "End of world: ",/h,WorldEnd
    assert WorldEnd <= #4000
    savebin "Build/world.bin",#0800,WorldEnd-#0800
