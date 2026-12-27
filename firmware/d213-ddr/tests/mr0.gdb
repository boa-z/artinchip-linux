# SPDX-License-Identifier: MIT
# QEMU only. Original Linux PBP SHA256 50c656598e612c7145fb791ef59857a701dfb1f948686fe6b23d219038fa4fd9.
# Start at reset with boot-pbp=on and the matching stock NAND.
set pagination off
define check-stage
  thbreak *$arg0
  continue
  if $pc != $arg0 || $arg1 != $arg2
    python raise gdb.GdbError('Unexpected D213 PBP stage or register')
  end
  printf "PC=%#lx observed=%#lx\n", $pc, $arg1
end
check-stage 0x103f6e $x15 0
check-stage 0x1043fe $x10 15
if $x11 != 300
  python raise gdb.GdbError('Unexpected timing multiplier')
end
check-stage 0x104402 $x10 5
check-stage 0x1045ce $x23 0x1070
if $x15 != 5
  python raise gdb.GdbError('Unexpected timing input')
end
check-stage 0x1045ee $x13 0x1046a0
check-stage 0x10460c $x23 0x1a70
check-stage 0x10551c $x15 0x7f3
if *(unsigned int *)0x18500054 != 0x1a70
  python raise gdb.GdbError('Unexpected PHY MR0')
end
printf "D213 Linux PBP MR0 calculation OK\n"
