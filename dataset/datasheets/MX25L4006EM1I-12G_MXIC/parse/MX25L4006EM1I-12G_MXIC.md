MX25L4006E

## DATASHEET

## Contents

FEATURES....4
GENERAL DESCRIPTION....5
PIN CONFIGURATIONS....5
PIN DESCRIPTION....5
BLOCK DIAGRAM....6
MEMORY ORGANIZATION....7
Table 1. Memory Organization....7
DEVICE OPERATION....8
Figure 1. Serial Peripheral Interface Modes Supported....8
DATA PROTECTION....9
Table 2. Protected Area Sizes....9
HOLD FEATURE....10
Figure 2. Hold Condition Operation....10
Table 3. COMMAND DEFINITION....11
COMMAND DESCRIPTION....12
(1) Write Enable (WREN)....12
(2) Write Disable (WRDI)....12
(3) Read Status Register (RDSR)....13
(4) Write Status Register (WRSR)....14
Table 4. Protection Modes....14
(5) Read Data Bytes (READ)....15
(6) Read Data Bytes at Higher Speed (FAST\_READ)....15
(7) Dual Output Mode (DREAD)....15
(8) Sector Erase (SE)....15
(9) Block Erase (BE)....16
(10) Chip Erase (CE)....16
(11) Page Program (PP)....16
(12) Deep Power-down (DP)....17
(13) Release from Deep Power-down (RDP), Read Electronic Signature (RES)....17
(14) Read Identification (RDID)....18
(15) Read Electronic Manufacturer ID & Device ID (REMS)....18
Table 5. ID Definitions....18
POWER-ON STATE....19
ELECTRICAL SPECIFICATIONS....20
ABSOLUTE MAXIMUM RATINGS....20
Figure 3.Maximum Negative Overshoot Waveform....20
CAPACITANCE TA = 25°C, f = 1.0 MHz....20
Figure 4. Maximum Positive Overshoot Waveform....20
Figure 5. INPUT TEST WAVEFORMS AND MEASUREMENT LEVEL....21
Figure 6. OUTPUT LOADING....21

Table 6. DC CHARACTERISTICS (Temperature = -40°C to 85°C, VCC = 2.7V \~ 3.6V) ..... 22
Table 7. AC CHARACTERISTICS (Temperature = -40°C to 85°C, VCC = 2.7V \~ 3.6V) ..... 23
Table 8. Power-Up Timing ..... 24
Timing Analysis ..... 25
Figure 7. Serial Input Timing ..... 25
Figure 8. Output Timing ..... 25
Figure 9. Hold Timing ..... 26
Figure 10. WP# Disable Setup and Hold Timing during WRSR when SRWD=1 ..... 26
Figure 11. Write Enable (WREN) Sequence (Command 06) ..... 27
Figure 12. Write Disable (WRDI) Sequence (Command 04) ..... 27
Figure 13. Read Status Register (RDSR) Sequence (Command 05) ..... 27
Figure 14. Write Status Register (WRSR) Sequence (Command 01) ..... 28
Figure 15. Read Data Bytes (READ) Sequence (Command 03) ..... 28
Figure 16. Read at Higher Speed (FAST\_READ) Sequence (Command 0B) ..... 29
Figure 17. Dual Output Read Mode Sequence (Command 3B) ..... 29
Figure 18. Sector Erase (SE) Sequence (Command 20) ..... 30
Figure 19. Block Erase (BE) Sequence (Command 52 or D8) ..... 30
Figure 20. Chip Erase (CE) Sequence (Command 60 or C7) ..... 30
Figure 21. Page Program (PP) Sequence (Command 02) ..... 31
Figure 22. Deep Power-down (DP) Sequence (Command B9) ..... 31
Figure 23. Release from Deep Power-down and Read Electronic Signature (RES) Sequence (Command AB) .. ..... 32
Figure 24. Release from Deep Power-down (RDP) Sequence (Command AB) ..... 32
Figure 25. Read Identification (RDID) Sequence (Command 9F) ..... 33
Figure 26. Read Electronic Manufacturer & Device ID (REMS) Sequence (Command 90) ..... 33
Figure 27. Power-up Timing ..... 34
OPERATING CONDITIONS ..... 35
Figure 28. AC Timing at Device Power-Up ..... 35
Figure 29. Power-Down Sequence ..... 36
ERASE AND PROGRAMMING PERFORMANCE ..... 37
DATA RETENTION ..... 37
LATCH-UP CHARACTERISTICS ..... 37
ORDERING INFORMATION ..... 38
PART NAME DESCRIPTION ..... 39
PACKAGE INFORMATION ..... 40
REVISION HISTORY ..... 45

## FEATURES

## GENERAL

• Serial Peripheral Interface compatible -- Mode 0 and Mode 3

• 4,194,304 x 1 bit structure or 2,097,152 x 2 bits (Dual Output mode) structure

• 128 Equal Sectors with 4K byte each

\- Any Sector can be erased individually

• 8 Equal Blocks with 64K byte each

\- Any Block can be erased individually

• Single Power Supply Operation

\- 2.7 to 3.6 volt for read, erase, and program operations

• Latch-up protected to 100mA from -1V to Vcc +1V

## PERFORMANCE

• High Performance

\- Fast access time: 86MHz serial clock

\- Serial clock of Dual Output mode: 80MHz

\- Fast program time: 1.4ms(typ.) and 5ms(max.)/page (256-byte per page)

\- Byte program time: 9us

\- Fast erase time: 60ms(typ.)/sector (4K-byte per sector) ; 0.7s(typ.)/block (64K-byte per block)

• Low Power Consumption

\- Low active read current: 12mA(max.) at 86MHz and 4mA(max.) at 33MHz

\- Low active programming current: 20mA (max.)

\- Low active erase current: 20mA (max.)

\- Low standby current: 25uA (max.)

\- Deep power-down mode 5uA (typ.)

• Minimum 100,000 erase/program cycles

• 20 years data retention

## SOFTWARE FEATURES

• Input Data Format

\- 1-byte Command code

• Block Lock protection

\- The BP0\~BP2 status bit defines the size of the area to be software protected against Program and Erase instructions

• Auto Erase and Auto Program Algorithm

\- Automatically erases and verifies data at selected sector - Automatically programs and verifies data at selected page by an internal algorithm that automatically times the program pulse widths (Any page to be programed should have page in the erased state first)

• Status Register Feature

• Electronic Identification

\- JEDEC 2-byte Device ID

\- RES command, 1-byte Device ID

## HARDWARE FEATURES

• PACKAGE

\- 8-pin SOP (150mil)

\- 8-pin SOP (200mil)

\- 8-pin PDIP (300mil)

\- 8-land WSON (6x5mm, 0.8mm package height)

\- 8-land USON (2x3x0.6mm)

\- All devices are RoHS Compliant

## GENERAL DESCRIPTION

The device features a serial peripheral interface and software protocol allowing operation on a simple 3-wire bus. The four bus signals are a clock input (SCLK), a serial data input (SI), a serial data output (SO), and a chip select (CS#). Serial access to the device is enabled by CS# input.

When it is in Dual Output read mode, the SI and SO pins become SIO0 and SIO1 pins for data output.

The device provides sequential read operation on whole chip.

After program/erase command is issued, auto program/ erase algorithms which program/ erase and verify the specified page or sector/block locations will be executed. Program command is executed on byte basis, or page basis, or word basis for erase command is executes on sector, or block, or whole chip basis.

To provide user with ease of interface, a status register is included to indicate the status of the chip. The status read command can be issued to detect completion status of a program or erase operation via WIP bit.

When the device is not in operation and CS# is high, it is put in standby mode.

The device utilizes Macronix's proprietary memory cell, which reliably stores memory contents even after 100,000 program and erase cycles.

PIN CONFIGURATIONS  
8-PIN SOP (150/200mil)  
![](images/3c0e4604b2d6160eb8b812baa61e58ea0b2466584b36fefd73a5b8bcb5cb7a78.jpg)

8-PIN PDIP (300mil)  
![](images/a84c4db51ff15c6e45afe6b315258b278b1e6778728a9b3bd98df9bd9b1c0442.jpg)

PIN DESCRIPTION

<table><tr><td>SYMBOL</td><td>DESCRIPTION</td></tr><tr><td>CS#</td><td>Chip Select</td></tr><tr><td>SI/SIO0</td><td>Serial Data Input (for 1 x I/O) / Serial Data Input &amp; Output (for Dual Output mode)</td></tr><tr><td>SO/SIO1</td><td>Serial Data Output (for 1 x I/O) / Serial Data Output (for Dual Output mode)</td></tr><tr><td>SCLK</td><td>Clock Input</td></tr><tr><td>WP#</td><td>Write Protection</td></tr><tr><td>HOLD#</td><td>Hold, to pause the device without deselecting the device</td></tr><tr><td>VCC</td><td>+ 3.3V Power Supply</td></tr><tr><td>GND</td><td>Ground</td></tr></table>

## 8-LAND, WSON (6x5mm)

![](images/c42e64697cfea5d007cd8e58b1d9810e3f5bd1b5825b86b8372fd92f7022d6e0.jpg)

8-LAND USON (2x3mm)  
![](images/8cade1674e7be01fbd7954c95e20587de8ebd210425f88d40017246e3ac6eefb.jpg)

## BLOCK DIAGRAM

![](images/1b7000e6087d89a7a7543b102c49d5af4df4348dcab6ef6386e917e45ee1388b.jpg)

## MEMORY ORGANIZATION

## Table 1. Memory Organization

<table><tr><td>Block</td><td>Sector</td><td colspan="2">Address Range</td></tr><tr><td rowspan="3">7</td><td>127</td><td>07F000h</td><td>07FFFFh</td></tr><tr><td>:</td><td>:</td><td>:</td></tr><tr><td>112</td><td>070000h</td><td>070FFFh</td></tr><tr><td rowspan="3">6</td><td>111</td><td>06F000h</td><td>06FFFFh</td></tr><tr><td>:</td><td>:</td><td>:</td></tr><tr><td>96</td><td>060000h</td><td>060FFFh</td></tr><tr><td rowspan="3">5</td><td>95</td><td>05F000h</td><td>05FFFFh</td></tr><tr><td>:</td><td>:</td><td>:</td></tr><tr><td>80</td><td>050000h</td><td>050FFFh</td></tr><tr><td rowspan="3">4</td><td>79</td><td>04F000h</td><td>04FFFFh</td></tr><tr><td>:</td><td>:</td><td>:</td></tr><tr><td>64</td><td>040000h</td><td>040FFFh</td></tr><tr><td rowspan="3">3</td><td>63</td><td>03F000h</td><td>03FFFFh</td></tr><tr><td>:</td><td>:</td><td>:</td></tr><tr><td>48</td><td>030000h</td><td>030FFFh</td></tr><tr><td rowspan="3">2</td><td>47</td><td>02F000h</td><td>02FFFFh</td></tr><tr><td>:</td><td>:</td><td>:</td></tr><tr><td>32</td><td>020000h</td><td>020FFFh</td></tr><tr><td rowspan="3">1</td><td>31</td><td>01F000h</td><td>01FFFFh</td></tr><tr><td>:</td><td>:</td><td>:</td></tr><tr><td>16</td><td>010000h</td><td>010FFFh</td></tr><tr><td rowspan="6">0</td><td>15</td><td>00F000h</td><td>00FFFFh</td></tr><tr><td>:</td><td>:</td><td>:</td></tr><tr><td>3</td><td>003000h</td><td>003FFFh</td></tr><tr><td>2</td><td>002000h</td><td>002FFFh</td></tr><tr><td>1</td><td>001000h</td><td>001FFFh</td></tr><tr><td>0</td><td>000000h</td><td>000FFFh</td></tr></table>

## DEVICE OPERATION

1. Before a command is issued, status register should be checked to ensure device is ready for the intended operation.

2. When incorrect command is inputted to this LSI, this LSI becomes standby mode and keeps the standby mode until next CS# falling edge. In standby mode, SO pin of this LSI should be High-Z. The CS# falling time needs to follow tCHCL spec.

3. When correct command is inputted to this LSI, this LSI becomes active mode and keeps the active mode unti next CS# rising edge. The CS# rising time needs to follow tCLCH spec.

4. Input data is latched on the rising edge of Serial Clock(SCLK) and data shifts out on the falling edge of SCLK. The difference of serial peripheral interface mode 0 and mode 3 is shown as Figure 1.

5. For the following instructions: RDID, RDSR, READ, FAST\_READ, DREAD, RES and REMS the shifted-in instruction sequence is followed by a data-out sequence. After any bit of data being shifted out, the CS# can be high. For the following instructions: WREN, WRDI, WRSR, SE, BE, CE, PP, RDP and DP the CS# must go high exactly at the byte boundary; otherwise, the instruction will be rejected and not executed.

6. During the progress of Write Status Register, Program, Erase operation, to access the memory array is neglected and not affect the current operation of Write Status Register, Program, Erase.

Figure 1. Serial Peripheral Interface Modes Supported  
![](images/44355b65115d96bd0d505ff9ba4c6e2c2eaf7ed86eba5b552a450aa224a06ef0.jpg)

## Note:

CPOL indicates clock polarity of serial master, CPOL=1 for SCLK high while idle, CPOL=0 for SCLK low while not transmitting. CPHA indicates clock phase. The combination of CPOL bit and CPHA bit decides which serial mode is supported.

## DATA PROTECTION

The device is designed to offer protection against accidental erasure or programming caused by spurious system level signals that may exist during power transition. During power up the device automatically resets the state machine in the standby mode. In addition, with its control register architecture, alteration of the memory contents only occurs after successful completion of specific command sequences. The device also incorporates several features to prevent inadvertent write cycles resulting from VCC power-up and power-down transition or system noise.

• Valid command length checking: The command length will be checked whether it is at byte base and completed on byte boundary.

• Write Enable (WREN) command: WREN command is required to set the Write Enable Latch bit (WEL) before other command to change data. The WEL bit will return to reset stage under following situation: - Power-up

\- Write Disable (WRDI) command completion

\- Write Status Register (WRSR) command completion

\- Page Program (PP) command completion

\- Sector Erase (SE) command completion

\- Block Erase (BE) command completion

\- Chip Erase (CE) command completion

• Deep Power Down Mode: By entering deep power down mode, the flash device also is under protected from writing all commands except Release from deep power down mode command (RDP) and Read Electronic Signature command (RES).

I. Block lock protection

\- Software Protection Mode (SPM): by using BP0-BP2 bits to set the part of Flash protected from data change.

\- Hardware Protection Mode (HPM): by using WP# going low to protect the BP0-BP2 bits and SRWD bit from data change.

Table 2. Protected Area Sizes

<table><tr><td colspan="3">Status bit</td><td rowspan="2">Protect level</td><td rowspan="2">4Mb</td></tr><tr><td>BP2</td><td>BP1</td><td>BP0</td></tr><tr><td>0</td><td>0</td><td>0</td><td>0 (none)</td><td>None</td></tr><tr><td>0</td><td>0</td><td>1</td><td>1 (1 block)</td><td>Block 7</td></tr><tr><td>0</td><td>1</td><td>0</td><td>2 (2 blocks)</td><td>Block 6-7</td></tr><tr><td>0</td><td>1</td><td>1</td><td>3 (4 blocks)</td><td>Block 4-7</td></tr><tr><td>1</td><td>0</td><td>0</td><td>4 (8 blocks)</td><td>All</td></tr><tr><td>1</td><td>0</td><td>1</td><td>5 (All)</td><td>All</td></tr><tr><td>1</td><td>1</td><td>0</td><td>6 (All)</td><td>All</td></tr><tr><td>1</td><td>1</td><td>1</td><td>7 (All)</td><td>All</td></tr></table>

## HOLD FEATURE

HOLD# pin signal goes low to hold any serial communications with the device. The HOLD feature will not stop the operation of write status register, programming, or erasing in progress.

The operation of HOLD requires Chip Select(CS#) keeping low and starts on falling edge of HOLD# pin signa while Serial Clock (SCLK) signal is being low (if Serial Clock signal is not being low, HOLD operation will not start until Serial Clock signal being low). The HOLD condition ends on the rising edge of HOLD# pin signal while Serial Clock(SCLK) signal is being low( if Serial Clock signal is not being low, HOLD operation will not end until Serial Clock being low), see Figure 2.

Figure 2. Hold Condition Operation  
![](images/a81954f455f145eee669c89ccb7e882f9e7f700c7d47a81ef50955875a1c6925.jpg)  
The Serial Data Output (SO) is high impedance, both Serial Data Input (SI) and Serial Clock (SCLK) are don't care during the HOLD operation. If Chip Select (CS#) drives high during HOLD operation, it will reset the internal logic of the device. To re-start communication with chip, the HOLD# must be at high and CS# must be at low.

Table 3. COMMAND DEFINITION

<table><tr><td>COMMAND (byte)</td><td>WREN (write Enable)</td><td>WRDI (write disable)</td><td>WRSR (write status register)</td><td>RDID (read identification)</td><td>RDSR (read status register)</td><td>READ (read data)</td><td>Fast Read (fast read data)</td></tr><tr><td>1st</td><td>06 Hex</td><td>04 Hex</td><td>01 Hex</td><td>9F Hex</td><td>05 Hex</td><td>03 Hex</td><td>0B Hex</td></tr><tr><td>2nd</td><td></td><td></td><td></td><td></td><td></td><td>AD1</td><td>AD1</td></tr><tr><td>3rd</td><td></td><td></td><td></td><td></td><td></td><td>AD2</td><td>AD2</td></tr><tr><td>4th</td><td></td><td></td><td></td><td></td><td></td><td>AD3</td><td>AD3</td></tr><tr><td>5th</td><td></td><td></td><td></td><td></td><td></td><td></td><td>x</td></tr><tr><td>Action</td><td>sets the (WEL) write enable latch bit</td><td>reset the (WEL) write enable latch bit</td><td>to write new status register</td><td>output the manufacturer ID and 2-byte device ID</td><td>to read out the status register</td><td>n bytes read out until CS# goes high</td><td>n bytes read out until CS# goes high</td></tr></table>

<table><tr><td>COMMAND (byte)</td><td>RES (Read Electronic ID)</td><td>REMS (Read Electronic Manufacturer &amp; Device ID)</td><td>DREAD (Double Output Mode command)</td><td>SE (Sector Erase)</td><td>BE (Block Erase)</td><td>CE (Chip Erase)</td><td>PP (Page Program)</td></tr><tr><td>1st</td><td>AB Hex</td><td>90 Hex</td><td>3B Hex</td><td>20 Hex</td><td>52 or D8 Hex</td><td>60 or C7 Hex</td><td>02 Hex</td></tr><tr><td>2nd</td><td>x</td><td>x</td><td>AD1</td><td>AD1</td><td>AD1</td><td></td><td>AD1</td></tr><tr><td>3rd</td><td>x</td><td>x</td><td>AD2</td><td>AD2</td><td>AD2</td><td></td><td>AD2</td></tr><tr><td>4th</td><td>x</td><td>ADD(1)</td><td>AD3</td><td>AD3</td><td>AD3</td><td></td><td>AD3</td></tr><tr><td>5th</td><td></td><td></td><td>Dummy</td><td></td><td></td><td></td><td></td></tr><tr><td>Action</td><td>to read out 1-byte Device ID</td><td>Output the manufacturer ID and device ID</td><td>n bytes read out by Dual Output until CS# goes high</td><td>to erase the selected sector</td><td>to erase the selected block</td><td>to erase whole chip</td><td>to program the selected page</td></tr></table>

<table><tr><td>COMMAND (byte)</td><td>DP (Deep Power Down)</td><td>RDP (Release from Deep Power-down)</td></tr><tr><td>1st</td><td>B9 Hex</td><td>AB Hex</td></tr><tr><td>2nd</td><td></td><td></td></tr><tr><td>3rd</td><td></td><td></td></tr><tr><td>4th</td><td></td><td></td></tr><tr><td>5th</td><td></td><td></td></tr><tr><td>Action</td><td>enters deep power down mode</td><td>release from deep power down mode</td></tr></table>

(1) ADD=00H will output the manufacturer's ID first and ADD=01H will output device ID first.  
(2) It is not recommended to adopt any other code which is not in the above command definition table.

## COMMAND DESCRIPTION

## (1) Write Enable (WREN)

The Write Enable (WREN) instruction is for setting Write Enable Latch (WEL) bit. For those instructions like PP, SE, BE, CE, and WRSR, which are intended to change the device content, should be set every time after the WREN instruction setting the WEL bit.

The sequence is shown as Figure 11.

## (2) Write Disable (WRDI)

The Write Disable (WRDI) instruction is for resetting Write Enable Latch (WEL) bit.

The sequence is shown as Figure 12.

The WEL bit is reset by following situations:

\- Power-up

\- Write Disable (WRDI) instruction completion

\- Write Status Register (WRSR) instruction completion

\- Page Program (PP) instruction completion

\- Sector Erase (SE) instruction completion

\- Block Erase (BE) instruction completion

\- Chip Erase (CE) instruction completion

## (3) Read Status Register (RDSR)

The RDSR instruction is for reading Status Register Bits. The Read Status Register can be read at any time (even in program/erase/write status register condition) and continuously. It is recommended to check the Write in Progress (WIP) bit before sending a new instruction when a program, erase, or write status register operation is in progress.

The sequence is shown as Figure 13.

The definition of the status register bits is as below:

WIP bit. The Write in Progress (WIP) bit, a volatile bit, indicates whether the device is busy in program/erase/write status register progress. When WIP bit sets to 1, which means the device is busy in program/erase/write status register progress. When WIP bit sets to 0, which means the device is not in progress of program/erase/write status register cycle.

WEL bit. The Write Enable Latch (WEL) bit, a volatile bit, indicates whether the device is set to internal write enable latch. When WEL bit sets to 1, which means the internal write enable latch is set, the device can accept program/ erase/write status register instruction. When WEL bit sets to 0, which means no internal write enable latch; the device will not accept program/erase/write status register instruction.

BP2, BP1, BP0 bits. The Block Protect (BP2, BP1, BP0) bits, non-volatile bits, indicate the protected area(as defined in table 2) of the device to against the program/erase instruction without hardware protection mode being set. To write the Block Protect (BP2, BP1, BP0) bits requires the Write Status Register (WRSR) instruction to be executed. Those bits define the protected area of the memory to against Page Program (PP), Sector Erase (SE), Block Erase (BE) and Chip Erase(CE) instructions (only if all Block Protect bits set to 0, the CE instruction can be executed)

SRWD bit. The Status Register Write Disable (SRWD) bit, non-volatile bit, is operated together with Write Protection (WP#) pin for providing hardware protection mode. The hardware protection mode requires SRWD sets to 1 and WP# pin signal is low stage. In the hardware protection mode, the Write Status Register (WRSR) instruction is no longer accepted for execution and the SRWD bit and Block Protect bits (BP2, BP1, BP0) are read only.

<table><tr><td>bit 7</td><td>bit 6</td><td>bit 5</td><td>bit 4</td><td>bit 3</td><td>bit 2</td><td>bit 1</td><td>bit 0</td></tr><tr><td>SRWD Status Register Write Protect</td><td>0</td><td>0</td><td>BP2 (the level of protected block)</td><td>BP1 (the level of protected block)</td><td>BP0 (the level of protected block)</td><td>WEL (write enable latch)</td><td>WIP (write in progress bit)</td></tr><tr><td>1= status register write disable</td><td>0</td><td>0</td><td>(note 1)</td><td>(note 1)</td><td>(note 1)</td><td>1=write enable0=not write enable</td><td>1=write operation0=not in write operation</td></tr></table>

## Note:

1. See the table "Protected Area Sizes".

## (4) Write Status Register (WRSR)

The WRSR instruction is for changing the values of Status Register Bits. Before sending WRSR instruction, the Write Enable (WREN) instruction must be decoded and executed to set the Write Enable Latch (WEL) bit in advance. The WRSR instruction can change the value of Block Protect (BP2, BP1, BP0) bits to define the protected area of memory (as shown in table 2). The WRSR also can set or reset the Status Register Write Disable (SRWD) bit in accordance with Write Protection (WP#) pin signal. The WRSR instruction cannot be executed once the Hardware Protected Mode (HPM) is entered

The sequence is shown as Figure 14.

The WRSR instruction has no effect on b6, b5, b1, b0 of the status register.

The CS# must go high exactly at the byte boundary; otherwise, the instruction will be rejected and not executed. The self-timed Write Status Register cycle time (tW) is initiated as soon as Chip Select (CS#) goes high. The Write in Progress (WIP) bit still can be check out during the Write Status Register cycle is in progress. The WIP sets 1 during the tW timing, and sets 0 when Write Status Register Cycle is completed, and the Write Enable Latch (WEL) bit is reset.

Table 4. Protection Modes

<table><tr><td>Mode</td><td>Status register condition</td><td>WP# and SRWD bit status</td><td>Memory</td></tr><tr><td>Software protection mode (SPM)</td><td>Status register can be written in (WEL bit is set to &quot;1&quot;) and the SRWD, BP2-BP0 bits can be changed</td><td>WP#=1 and SRWD bit=0, or WP#=0 and SRWD bit=0, or WP#=1 and SRWD=1</td><td>The protected area cannot be program or erase.</td></tr><tr><td>Hardware protection mode (HPM)</td><td>The SRWD, BP2-BP0 of status register bits cannot be changed</td><td>WP#=0, SRWD bit=1</td><td>The protected area cannot be program or erase.</td></tr></table>

## Note:

1. As defined by the values in the Block Protect (BP2, BP1, BP0) bits of the Status Register, as shown in Table 2.

As the above table showing, the summary of the Software Protected Mode (SPM) and Hardware Protected Mode (HPM).

## Software Protected Mode (SPM):

When SRWD bit=0, no matter WP# is low or high, the WREN instruction may set the WEL bit and can change the values of SRWD, BP2, BP1, BP0. The protected area, which is defined by BP2, BP1, BP0, is at software protected mode (SPM).

When SRWD bit=1 and WP# is high, the WREN instruction may set the WEL bit can change the values of SRWD, BP2, BP1, BP0. The protected area, which is defined by BP2, BP1, BP0, is at software protected mode (SPM).

Note: If SRWD bit=1 but WP# is low, it is impossible to write the Status Register even if the WEL bit has previously been set. It is rejected to write the Status Register and not be executed.

## Hardware Protected Mode (HPM):

When SRWD bit=1, and then WP# is low (or WP# is low before SRWD bit=1), it enters the hardware protected mode (HPM). The data of the protected area is protected by software protected mode by BP2, BP1, BP0 and hardware protected mode by the WP# to against data modification.

Note: to exit the hardware protected mode requires WP# driving high once the hardware protected mode is entered. If the WP# pin is permanently connected to high, the hardware protected mode can never be entered; only can use software protected mode via BP2, BP1, BP0.

## (5) Read Data Bytes (READ)

The read instruction is for reading data out. The address is latched on rising edge of SCLK, and data shifts out on the falling edge of SCLK at a maximum frequency fR. The first address byte can be at any location. The address is automatically increased to the next higher address after each byte data is shifted out, so the whole memory can be read out at a single READ instruction. The address counter rolls over to 0 when the highest address has been reached.

The sequence is shown as Figure 15.

## (6) Read Data Bytes at Higher Speed (FAST\_READ)

The FAST\_READ instruction is for quickly reading data out. The address is latched on rising edge of SCLK, and data of each bit shifts out on the falling edge of SCLK at a maximum frequency fC. The first address byte can be at any location. The address is automatically increased to the next higher address after each byte data is shifted out, so the whole memory can be read out at a single FAST\_READ instruction. The address counter rolls over to 0 when the highest address has been reached.

The sequence is shown as Figure 16.

While Program/Erase/Write Status Register cycle is in progress, FAST\_READ instruction is rejected without any impact on the Program/Erase/Write Status Register current cycle.

## (7) Dual Output Mode (DREAD)

The DREAD instruction enable double throughput of Serial Flash in read mode. The address is latched on rising edge of SCLK, and data of every two bits(interleave on 1I/2O pins) shift out on the falling edge of SCLK at a maximum frequency fT. The first address byte can be at any location. The address is automatically increased to the next higher address after each byte data is shifted out, so the whole memory can be read out at a single DREAD instruction. The address counter rolls over to 0 when the highest address has been reached. Once writing DREAD instruction, the following address/dummy/data out will perform as 2-bit instead of previous 1-bit.

The sequence is shown as Figure 17.

While Program/Erase/Write Status Register cycle is in progress, DREAD instruction is rejected without any impact on the Program/Erase/Write Status Register current cycle.

The DREAD only perform read operation. Program/Erase /Read ID/Read status....operation do not support DREAD throughputs.

## (8) Sector Erase (SE)

The Sector Erase (SE) instruction is for erasing the data of the chosen sector to be "1". A Write Enable (WREN) instruction must execute to set the Write Enable Latch (WEL) bit before sending the Sector Erase (SE). Any address of the sector (see table 1) is a valid address for Sector Erase (SE) instruction. The CS# must go high exactly at the byte boundary (the latest eighth of address byte been latched-in); otherwise, the instruction will be rejected and not executed.

Address bits [Am-A12] (Am is the most significant address) select the sector address.

## The sequence is shown as Figure 18.

The self-timed Sector Erase Cycle time (tSE) is initiated as soon as Chip Select (CS#) goes high. The Write in Progress (WIP) bit still can be check out during the Sector Erase cycle is in progress. The WIP sets 1 during the tSE timing, and sets 0 when Sector Erase Cycle is completed, and the Write Enable Latch (WEL) bit is reset. If the page is protected by BP2, BP1, BP0 bits, the Sector Erase (SE) instruction will not be executed on the page.

## (9) Block Erase (BE)

The Block Erase (BE) instruction is for erasing the data of the chosen block to be "1". A Write Enable (WREN) instruction must execute to set the Write Enable Latch (WEL) bit before sending the Block Erase (BE). Any address of the block (see table 1) is a valid address for Block Erase (BE) instruction. The CS# must go high exactly at the byte boundary (the latest eighth of address byte been latched-in); otherwise, the instruction will be rejected and not executed.

## The sequence is shown as Figure 19.

The self-timed Block Erase Cycle time (tBE) is initiated as soon as Chip Select (CS#) goes high. The Write in Progress (WIP) bit still can be check out during the Sector Erase cycle is in progress. The WIP sets 1 during the tBE timing, and sets 0 when Sector Erase Cycle is completed, and the Write Enable Latch (WEL) bit is reset. If the page is protected by BP2, BP1, BP0 bits, the Block Erase (BE) instruction will not be executed on the page.

## (10) Chip Erase (CE)

The Chip Erase (CE) instruction is for erasing the data of the whole chip to be "1". A Write Enable (WREN) instruction must execute to set the Write Enable Latch (WEL) bit before sending the Chip Erase (CE). Any address of the sector (see table 1) is a valid address for Chip Erase (CE) instruction. The CS# must go high exactly at the byte boundary( the latest eighth of address byte been latched-in); otherwise, the instruction will be rejected and not ex ecuted.

## The sequence is shown as Figure 20.

The self-timed Chip Erase Cycle time (tCE) is initiated as soon as Chip Select (CS#) goes high. The Write in Progress (WIP) bit still can be check out during the Chip Erase cycle is in progress. The WIP sets 1 during the tCE timing, and sets 0 when Chip Erase Cycle is completed, and the Write Enable Latch (WEL) bit is reset. If the chip is protected by BP2, BP1, BP0 bits, the Chip Erase (CE) instruction will not be executed. It will be only executed when BP2, BP1, BP0 all set to "0".

## (11) Page Program (PP)

The Page Program (PP) instruction is for programming the memory to be "0". A Write Enable (WREN) instruction must execute to set the Write Enable Latch (WEL) bit before sending the Page Program (PP). The device programs only the last 256 data bytes sent to the device. If the entire 256 data bytes are going to be programmed, A7- A0 (The eight least significant address bits) should be set to 0. If the eight least significant address bits (A7-A0) are not all 0, all transmitted data going beyond the end of the current page are programmed from the start address of the same page (from the address A7-A0 are all 0). If more than 256 bytes are sent to the device, the data of the last 256-byte is programmed at the request page and previous data will be disregarded. If less than 256 bytes are sent to the device, the data is programmed at the requested address of the page without effect on other address of the same page.

## The sequence is shown as Figure 21.

The CS# must be kept to low during the whole Page Program cycle; The CS# must go high exactly at the byte boundary( the latest eighth bit of data being latched in), otherwise the instruction will be rejected and will not be executed.

The self-timed Page Program Cycle time (tPP) is initiated as soon as Chip Select (CS#) goes high. The Write in Progress (WIP) bit still can be check out during the Page Program cycle is in progress. The WIP sets 1 during the tPP timing, and sets 0 when Page Program Cycle is completed, and the Write Enable Latch (WEL) bit is reset. If the page is protected by BP2, BP1, BP0 bits, the Page Program (PP) instruction will not be executed.

## (12) Deep Power-down (DP)

The Deep Power-down (DP) instruction is for setting the device on the minimizing the power consumption (to enter ing the Deep Power-down mode), the standby current is reduced from ISB1 to ISB2). The Deep Power-down mode requires the Deep Power-down (DP) instruction to enter, during the Deep Power-down mode, the device is not active and all Write/Program/Erase instruction are ignored. When CS# goes high, it's only in standby mode not deep power-down mode. It's different from Standby mode.

## The sequence is shown as Figure 22.

Once the DP instruction is set, all instruction will be ignored except the Release from Deep Power-down mode (RDP) and Read Electronic Signature (RES) instruction. (RES instruction to allow the ID been read out). When Power down, the deep power-down mode automatically stops, and when power-up, the device automatically is in standby mode. For RDP instruction the CS# must go high exactly at the byte boundary (the latest eighth bit of instruction code been latched-in); otherwise, the instruction will not executed. As soon as Chip Select (CS#) goes high, a delay of tDP is required before entering the Deep Power-down mode and reducing the current to ISB2.

## (13) Release from Deep Power-down (RDP), Read Electronic Signature (RES)

The Release from Deep Power-down (RDP) instruction is terminated by driving Chip Select (CS#) High. When Chip Select (CS#) is driven High, the device is put in the Stand-by Power mode. If the device was not previously in the Deep Power-down mode, the transition to the Stand-by Power mode is immediate. If the device was previously in the Deep Power-down mode, though, the transition to the Stand-by Power mode is delayed by tRES2, and Chip Select (CS#) must remain High for at least tRES2(max), as specified in Table 7. Once in the Stand-by Power mode, the device waits to be selected, so that it can receive, decode and execute instructions.

RES instruction is for reading out the old style of 8-bit Electronic Signature, whose values are shown as table of ID Definitions. This is not the same as RDID instruction. It is not recommended to use for new design. For new deisng, please use RDID instruction. Even in Deep power-down mode, the RDP and RES are also allowed to be executed, only except the device is in progress of program/erase/write cycle; there's no effect on the current program/erase write cycle in progress.

## The sequence is shown as Figure 23 and Figure 24.

The RES instruction is ended by CS# goes high after the ID been read out at least once. The ID outputs repeatedly if continuously send the additional clock cycles on SCLK while CS# is at low. If the device was not previously in Deep Power-down mode, the device transition to standby mode is immediate. If the device was previously in Deep Power-down mode, there's a delay of tRES2 to transit to standby mode, and CS# must remain to high at least tRES2(max). Once in the standby mode, the device waits to be selected, so it can be receive, decode, and execute instruction.

The RDP instruction is for releasing from Deep Power Down Mode.

## (14) Read Identification (RDID)

The RDID instruction is for reading the manufacturer ID of 1-byte and followed by Device ID of 2-byte. The MXIC Manufacturer ID is C2(hex), the memory type ID is 20(hex) as the first-byte device ID, and the individual device ID of second-byte ID is as followings: 13(hex) for MX25L4006E.

The sequence is shown as Figure 25.

While Program/Erase operation is in progress, it will not decode the RDID instruction, so there's no effect on the cycle of program/erase operation which is currently in progress. When CS# goes high, the device is at standby stage.

## (15) Read Electronic Manufacturer ID & Device ID (REMS)

The REMS instruction is an alternative to the Release from Power-down/Device ID instruction that provides both the JEDEC assigned manufacturer ID and the specific device ID.

The REMS instruction is very similar to the Release from Power-down/Device ID instruction. The instruction is initiated by driving the CS# pin low and shift the instruction code "90h" followed by two dummy bytes and one bytes address (A7\~A0). After which, the Manufacturer ID for MXIC (C2h) and the Device ID are shifted out on the falling edge of SCLK with most significant bit (MSB) first as shown in Figure 26. The Device ID values are listed in Table 5. ID Definitions. If the one-byte address is initially set to 01h, then the device ID will be read first and then followed by the Manufacturer ID. The Manufacturer and Device IDs can be read continuously, alternating from one to the other. The instruction is completed by driving CS# high.

Table 5. ID Definitions

<table><tr><td>Command Type</td><td colspan="3">MX25L4006E</td></tr><tr><td rowspan="2">RDID Command</td><td>manufacturer ID</td><td>memory type</td><td>memory density</td></tr><tr><td>C2</td><td>20</td><td>13</td></tr><tr><td rowspan="2">RES Command</td><td colspan="3">electronic ID</td></tr><tr><td colspan="3">12</td></tr><tr><td rowspan="2">REMS Command</td><td colspan="2">manufacturer ID</td><td>device ID</td></tr><tr><td colspan="2">C2</td><td>12</td></tr></table>

## POWER-ON STATE

The device is at below states when power-up:

\- Standby mode ( please note it is not deep power-down mode)

\- Write Enable Latch (WEL) bit is reset

The device must not be selected during power-up and power-down stage unless the VCC achieves below correct level:

\- VCC minimum at power-up stage and then after a delay of tVSL

\- GND at power-down

Please note that a pull-up resistor on CS# may ensure a safe and proper power-up/down level.

An internal power-on reset (POR) circuit may protect the device from data corruption and inadvertent data change during power up state.

For further protection on the device, if the VCC does not reach the VCC minimum level, the correct operation is not guaranteed. The write, read, erase, and program command should be sent after the below time delay:

\- tVSL after VCC reached VCC minimum level

The device can accept read command after VCC reached VCC minimum and a time delay of tVSL.

Please refer to the figure of "power-up timing".

## Note:

\- To stabilize the VCC level, the VCC rail decoupled by a suitable capacitor close to package pins is recommended. (generally around 0.1uF)

## ELECTRICAL SPECIFICATIONS

ABSOLUTE MAXIMUM RATINGS

<table><tr><td colspan="2">RATING</td><td>VALUE</td></tr><tr><td>Ambient Operating Temperature</td><td>Industrial (I) grade</td><td>-40°C to 85°C</td></tr><tr><td colspan="2">Storage Temperature</td><td>-55°C to 125°C</td></tr><tr><td colspan="2">Applied Input Voltage</td><td>-0.5V to 4.6V</td></tr><tr><td colspan="2">Applied Output Voltage</td><td>-0.5V to 4.6V</td></tr><tr><td colspan="2">VCC to Ground Potential</td><td>-0.5V to 4.6V</td></tr></table>

## Notes:

1. Stresses greater than those listed under ABSOLUTE MAXIMUM RATINGS may cause permanent damage to the device. This is stress rating only and functional operational sections of this specification is not implied. Exposure to absolute maximum rating conditions for extended period may affect reliability.

2. Specifications contained within the following tables are subject to change.

3. During voltage transitions, all pins may overshoot to 4.6V or -0.5V for period up to 20ns.

4. All input and output pins may overshoot to VCC+0.5V while $V C C { + } O . 5 V$ is smaller than or equal to 4.6V.

Figure 3.Maximum Negative Overshoot Waveform  
![](images/258e909d9939bbbd9306829e3cff928e55fc4cf8514e9ca3b51964f00c0ebca9.jpg)

Figure 4. Maximum Positive Overshoot Waveform  
![](images/b3eeb12abdf15612ae7ad372a40dd32308d874491bd8b6c8fd122afe437263bb.jpg)

CAPACITANCE ${ \sf T A } = 2 5 ^ { \circ } { \sf C } ,$ f = 1.0 MHz

<table><tr><td>SYMBOL</td><td>PARAMETER</td><td>MIN.</td><td>TYP</td><td>MAX.</td><td>UNIT</td><td>CONDITIONS</td></tr><tr><td>CIN</td><td>Input Capacitance</td><td></td><td></td><td>6</td><td>pF</td><td>VIN = 0V</td></tr><tr><td>COUT</td><td>Output Capacitance</td><td></td><td></td><td>8</td><td>pF</td><td>VOUT = 0V</td></tr></table>

Figure 5. INPUT TEST WAVEFORMS AND MEASUREMENT LEVEL  
![](images/0bed7243c4da97e5fb2d43b55d25a6cca26639f969d0e807f17425214d533797.jpg)  
Note: Input pulse rise and fall time are <5ns

Figure 6. OUTPUT LOADING  
![](images/7a229573e21eea55316f9318c2fb74e5dcc6e5694b92089eb6e5532ad6bcf61d.jpg)  
CL=30pF Including jig capacitance

Table 6. DC CHARACTERISTICS (Temperature $\underline { { \mathbf { \Pi } } } = - 4 0 ^ { \circ } \mathbf { C }$ to ${ \bf 8 5 ^ { \circ } C , }$ VCC = 2.7V \~ 3.6V)

<table><tr><td>Symbol</td><td>Parameter</td><td>Notes</td><td>MIN.</td><td>TYP.</td><td>MAX.</td><td>Units</td><td>Test Conditions</td></tr><tr><td>ILI</td><td>Input Load Current</td><td>1</td><td></td><td></td><td>±2</td><td>uA</td><td>VCC = VCC MaxVIN = VCC or GND</td></tr><tr><td>ILO</td><td>Output Leakage Current</td><td>1</td><td></td><td></td><td>±2</td><td>uA</td><td>VCC = VCC MaxVIN = VCC or GND</td></tr><tr><td>ISB1</td><td>VCC Standby Current</td><td>1</td><td></td><td></td><td>25</td><td>uA</td><td>VIN = VCC or GNDCS# = VCC</td></tr><tr><td>ISB2</td><td>Deep Power-down Current</td><td></td><td></td><td>5</td><td>10</td><td>uA</td><td>VIN = VCC or GNDCS# = VCC</td></tr><tr><td rowspan="3">ICC1</td><td rowspan="3">VCC Read</td><td rowspan="3">1</td><td></td><td></td><td>12</td><td>mA</td><td>f=86MHzSCLK=0.1VCC/0.9VCC, SO=Open</td></tr><tr><td></td><td></td><td>12</td><td>mA</td><td>f=66MHzSCLK=0.1VCC/0.9VCC, SO=Open</td></tr><tr><td></td><td></td><td>4</td><td>mA</td><td>f=33MHzSCLK=0.1VCC/0.9VCC, SO=Open</td></tr><tr><td>ICC2</td><td>VCC Program Current (PP)</td><td>1</td><td></td><td></td><td>20</td><td>mA</td><td>Program in ProgressCS# = VCC</td></tr><tr><td>ICC3</td><td>VCC Write Status Register (WRSR) Current</td><td></td><td></td><td></td><td>15</td><td>mA</td><td>Program status register in progress, CS#=VCC</td></tr><tr><td>ICC4</td><td>VCC Sector Erase Current (SE)</td><td>1</td><td></td><td></td><td>15</td><td>mA</td><td>Erase in Progress, CS#=VCC</td></tr><tr><td>ICC5</td><td>VCC Chip Erase Current (CE)</td><td>1</td><td></td><td></td><td>20</td><td>mA</td><td>Erase in Progress, CS#=VCC</td></tr><tr><td>VIL</td><td>Input Low Voltage</td><td></td><td>-0.5</td><td></td><td>0.3VCC</td><td>V</td><td></td></tr><tr><td>VIH</td><td>Input High Voltage</td><td></td><td>0.7VCC</td><td></td><td>VCC+0.4</td><td>V</td><td></td></tr><tr><td>VOL</td><td>Output Low Voltage</td><td></td><td></td><td></td><td>0.4</td><td>V</td><td>IOL = 1.6mA</td></tr><tr><td>VOH</td><td>Output High Voltage</td><td></td><td>VCC-0.2</td><td></td><td></td><td>V</td><td>IOH = -100uA</td></tr><tr><td>VWI</td><td>Low VCC Write Inhibit Voltage</td><td>3</td><td>2.1</td><td>2.3</td><td>2.5</td><td>V</td><td></td></tr></table>

## Notes:

1. Typical values at VCC = 3.3V, T = 25°C. These currents are valid for all product versions (package and speeds).

2. Typical value is calculated by simulation.

3. Not 100% tested.

Table 7. AC CHARACTERISTICS (Temperature $\underline { { \mathbf { \Pi } } } = - 4 0 ^ { \circ } \mathbf { C }$ to ${ \bf 8 5 ^ { \circ } C , }$ VCC = 2.7V \~ 3.6V)

<table><tr><td>Symbol</td><td>Alt.</td><td colspan="2">Parameter</td><td>Min.</td><td>Typ.</td><td>Max.</td><td>Unit</td></tr><tr><td>fSCLK</td><td>fC</td><td colspan="2">Clock Frequency for the following instructions: FAST_READ, PP, SE, BE, CE, DP, RES,RDP WREN, WRDI, RDID, RDSR, WRSR</td><td>DC</td><td></td><td>86</td><td>MHz</td></tr><tr><td>fRSCLK</td><td>fR</td><td colspan="2">Clock Frequency for READ instructions</td><td>DC</td><td></td><td>33</td><td>MHz</td></tr><tr><td>fTSCLK</td><td>fT</td><td colspan="2">Clock Frequency for DREAD instructions</td><td>DC</td><td></td><td>80</td><td>MHz</td></tr><tr><td rowspan="2">tCH(1)</td><td rowspan="2">tCLH</td><td rowspan="2">Clock High Time</td><td>@33MHz</td><td>13</td><td></td><td></td><td>ns</td></tr><tr><td>@86MHz</td><td>5.5</td><td></td><td></td><td>ns</td></tr><tr><td rowspan="2">tCL(1)</td><td rowspan="2">tCLL</td><td rowspan="2">Clock Low Time</td><td>@33MHz</td><td>13</td><td></td><td></td><td>ns</td></tr><tr><td>@86MHz</td><td>5.5</td><td></td><td></td><td>ns</td></tr><tr><td>tCLCH(2)</td><td></td><td colspan="2">Clock Rise Time (3) (peak to peak)</td><td>0.1</td><td></td><td></td><td>V/ns</td></tr><tr><td>tCHCL(2)</td><td></td><td colspan="2">Clock Fall Time (3) (peak to peak)</td><td>0.1</td><td></td><td></td><td>V/ns</td></tr><tr><td>tSLCH</td><td>tCSS</td><td colspan="2">CS# Active Setup Time (relative to SCLK)</td><td>7</td><td></td><td></td><td>ns</td></tr><tr><td>tCHSL</td><td></td><td colspan="2">CS# Not Active Hold Time (relative to SCLK)</td><td>7</td><td></td><td></td><td>ns</td></tr><tr><td>tDVCH</td><td>tDSU</td><td colspan="2">Data In Setup Time</td><td>2</td><td></td><td></td><td>ns</td></tr><tr><td>tCHDX</td><td>tDH</td><td colspan="2">Data In Hold Time</td><td>5</td><td></td><td></td><td>ns</td></tr><tr><td>tCHSH</td><td></td><td colspan="2">CS# Active Hold Time (relative to SCLK)</td><td>7</td><td></td><td></td><td>ns</td></tr><tr><td>tSHCH</td><td></td><td colspan="2">CS# Not Active Setup Time (relative to SCLK)</td><td>7</td><td></td><td></td><td>ns</td></tr><tr><td rowspan="2">tSHSL</td><td rowspan="2">tCSH</td><td rowspan="2">CS# Deselect Time</td><td>Read</td><td>15</td><td></td><td></td><td>ns</td></tr><tr><td>Write</td><td>40</td><td></td><td></td><td>ns</td></tr><tr><td>tSHQZ(2)</td><td>tDIS</td><td colspan="2">Output Disable Time</td><td></td><td></td><td>6</td><td>ns</td></tr><tr><td rowspan="2">tCLQV</td><td rowspan="2">tV</td><td rowspan="2">Clock Low to Output Valid</td><td>30pF</td><td></td><td></td><td>8</td><td>ns</td></tr><tr><td>15pF</td><td></td><td></td><td>6</td><td>ns</td></tr><tr><td>tCLQX</td><td>tHO</td><td colspan="2">Output Hold Time</td><td>0</td><td></td><td></td><td>ns</td></tr><tr><td>tHLCH</td><td></td><td colspan="2">HOLD# Setup Time (relative to SCLK)</td><td>5</td><td></td><td></td><td>ns</td></tr><tr><td>tCHHH</td><td></td><td colspan="2">HOLD# Hold Time (relative to SCLK)</td><td>5</td><td></td><td></td><td>ns</td></tr><tr><td>tHHCH</td><td></td><td colspan="2">HOLD Setup Time (relative to SCLK)</td><td>5</td><td></td><td></td><td>ns</td></tr><tr><td>tCHHL</td><td></td><td colspan="2">HOLD Hold Time (relative to SCLK)</td><td>5</td><td></td><td></td><td>ns</td></tr><tr><td>tHHQX(2)</td><td>tLZ</td><td colspan="2">HOLD to Output Low-Z</td><td></td><td></td><td>6</td><td>ns</td></tr><tr><td>tHLQZ(2)</td><td>tHZ</td><td colspan="2">HOLD# to Output High-Z</td><td></td><td></td><td>6</td><td>ns</td></tr><tr><td>tWHSL(4)</td><td></td><td colspan="2">Write Protect Setup Time</td><td>20</td><td></td><td></td><td>ns</td></tr><tr><td>tSHWL(4)</td><td></td><td colspan="2">Write Protect Hold Time</td><td>100</td><td></td><td></td><td>ns</td></tr><tr><td>tDP(2)</td><td></td><td colspan="2">CS# High to Deep Power-down Mode</td><td></td><td></td><td>10</td><td>us</td></tr><tr><td>tRES1(2)</td><td></td><td colspan="2">CS# High to Standby Mode without Electronic Signature Read</td><td></td><td></td><td>8.8</td><td>us</td></tr><tr><td>tRES2(2)</td><td></td><td colspan="2">CS# High to Standby Mode with Electronic Signature Read</td><td></td><td></td><td>8.8</td><td>us</td></tr><tr><td>tW</td><td></td><td colspan="2">Write Status Register Cycle Time</td><td></td><td>5</td><td>40</td><td>ms</td></tr><tr><td>tBP</td><td></td><td colspan="2">Byte-Program</td><td></td><td>9</td><td>300</td><td>us</td></tr><tr><td>tPP</td><td></td><td colspan="2">Page Program Cycle Time</td><td></td><td>1.4</td><td>5</td><td>ms</td></tr><tr><td>tSE</td><td></td><td colspan="2">Sector Erase Cycle Time</td><td></td><td>60</td><td>300</td><td>ms</td></tr><tr><td>tBE</td><td></td><td colspan="2">Block Erase Cycle Time</td><td></td><td>0.7</td><td>2</td><td>s</td></tr><tr><td>tCE</td><td></td><td colspan="2">Chip Erase Cycle Time</td><td></td><td>3.5</td><td>7.5</td><td>s</td></tr></table>

Note:  
1. tCH + tCL must be greater than or equal to 1/f (fC or fR).  
2. Value guaranteed by characterization, not 100% tested in production.  
3. Expressed as a slew-rate.  
4. Only applicable as a constraint for a WRSR instruction when SRWD is set at 1.  
5. Test condition is shown as Figure 3.  
6. The CS# rising time needs to follow tCLCH spec and CS# falling time needs to follow tCHCL spec.

Table 8. Power-Up Timing

<table><tr><td>Symbol</td><td>Parameter</td><td>Min.</td><td>Max.</td><td>Unit</td></tr><tr><td>tVSL(1)</td><td>VCC(min) to CS# low</td><td>200</td><td></td><td>us</td></tr></table>

Note: 1. The parameter is characterized only.

## INITIAL DELIVERY STATE

The device is delivered with the memory array erased: all bits are set to 1 (each byte contains FFh).

## Timing Analysis

Figure 7. Serial Input Timing  
![](images/5f52953ad6d4395b3e8a48b62b77b6da1943e18535aa867d7645328f85e9d089.jpg)

Figure 8. Output Timing  
![](images/274dee0690f8847eb9dabc252f18e15220cd7a7e94dd784c3a71cc4e063961ba.jpg)

Figure 9. Hold Timing  
![](images/f56f01cf4eec4b71237294788bb075465aaf29c746d2a7590ce0ddc9c3973d19.jpg)  
\* SI is "don't care" during HOLD operation.

Figure 10. WP# Disable Setup and Hold Timing during WRSR when SRWD=1  
![](images/16d2fc4c7345645144c21eda490c83db9480f1dc3aeb17546bb79a73030ea2af.jpg)

Figure 11. Write Enable (WREN) Sequence (Command 06)  
![](images/09fce5b448e06711a2eb607d42f47a2496fd93ebfb5ef8d6d5b629287071d3ac.jpg)

Figure 12. Write Disable (WRDI) Sequence (Command 04)  
![](images/43ce0cbd7aa6bad45729766704f5016278a4126711c52089a433deb731a4fcd6.jpg)

Figure 13. Read Status Register (RDSR) Sequence (Command 05)  
![](images/bc88a9ffe057168a7079fc92b95e4f8d0763050554d5a942862b7ca2218571bc.jpg)

Figure 14. Write Status Register (WRSR) Sequence (Command 01)  
![](images/2ecbfca6dee4237143214fe6aeffeaeb37a263149a61c18fb6bfe20e2aab9c9a.jpg)

Figure 15. Read Data Bytes (READ) Sequence (Command 03)  
![](images/8047bcf0befd2a0ab0a431e4b33ec3fc9d7881cbde5424be56b5562b97c0d71b.jpg)

![](images/67c248a1a0815ed6c5d52d10be0951de819027356b04e817fa982c2e665d685c.jpg)

Figure 16. Read at Higher Speed (FAST\_READ) Sequence (Command 0B)  
![](images/00954ebf7259ddb1bce252ebed028e33df69575ff2f4af32d36c8fa64f31923b.jpg)

Figure 17. Dual Output Read Mode Sequence (Command 3B)  
![](images/acbd590bea0b3128f77f298865ef289e3a9f9b2e2771a3450e37795cd883b8e5.jpg)

Figure 18. Sector Erase (SE) Sequence (Command 20)  
![](images/146e9b1ddb314e610ed002ccd6b107db85c8a7d0688090909b57daf939e0c721.jpg)  
Note: SE command is 20(hex).

Figure 19. Block Erase (BE) Sequence (Command 52 or D8)  
![](images/d90d7de19c57abd95b6d4508cfe8f652ef1536ba7bbba6002da620b747a712cf.jpg)  
Note: BE command is 52 or D8(hex).

Figure 20. Chip Erase (CE) Sequence (Command 60 or C7)  
![](images/fac0e1af1b9cd7fe735fffbe73d9e0a99d1faca9da570e7a779e6a3af8c0848b.jpg)  
Note: CE command is 60(hex) or C7(hex).

![](images/86af13b341c109d5d3a79ba2e9c827060b6de5cd3ff107496ee948e5cd7f7998.jpg)

Figure 21. Page Program (PP) Sequence (Command 02)  
![](images/a296405ec3affcf3da85efac4f8b87a7ff0e7695582feda9504f2645acae1184.jpg)

Figure 22. Deep Power-down (DP) Sequence (Command B9)  
![](images/424efb80ace180d8f971a830ebb4a09e06eedb8c95626a6379ff1d3d04d68b21.jpg)

Figure 23. Release from Deep Power-down and Read Electronic Signature (RES) Sequence (Command AB)  
![](images/f41a3e4a095bcb043b9a9640a67fbe87f3948b7d975614000ba4105960c7f279.jpg)

Figure 24. Release from Deep Power-down (RDP) Sequence (Command AB)  
![](images/fed2d9091c4954bb364250376ac33fe8488a008deb7bd35ddd8d930fbbde7941.jpg)

Figure 25. Read Identification (RDID) Sequence (Command 9F)  
![](images/658554af236d075abfc546dd64323fab925cc79aad957ddea9a338519e50d638.jpg)

Figure 26. Read Electronic Manufacturer & Device ID (REMS) Sequence (Command 90)  
![](images/afcaf672e7bc4ed6e4e13f3d6481f7397bff293cb8a01bedc77237034f55776e.jpg)  
(1) ADD=00H will output the manufacturer's ID first and ADD=01H will output device ID first.

Figure 27. Power-up Timing  
![](images/a8a543278a56986a72546382d982c20d65a21f39e4060b6aaa03d7851fd1e9b2.jpg)

## OPERATING CONDITIONS

## At Device Power-Up and Power-Down

AC timing illustrated in Figure 28 and Figure 29 are the supply voltages and the control signals at device power-up and power-down. If the timing in the figures is ignored, the device will not operate correctly.

During power-up and power down, CS# needs to follow the voltage applied on VCC to keep the device not be selected. The CS# can be driven low when VCC reach Vcc(min.) and wait a period of tVSL.

Figure 28. AC Timing at Device Power-Up  
![](images/5024ea7f8637c5c842c1da5785e567fd107cc352f9170305c3d0676caa502069.jpg)

<table><tr><td>Symbol</td><td>Parameter</td><td>Notes</td><td>Min.</td><td>Max.</td><td>Unit</td></tr><tr><td>tVR</td><td>VCC Rise Time</td><td>1</td><td>0.5</td><td>500000</td><td>us/V</td></tr></table>

## Notes :

1. Sampled, not 100% tested.

2. For AC spec tCHSL, tSLCH, tDVCH, tCHDX, tSHSL, tCHSH, tSHCH, tCHCL, tCLCH in the figure, please refer to "AC CHARACTERISTICS" table.

Figure 29. Power-Down Sequence  
During power down, CS# needs to follow the voltage drop on VCC to avoid mis-operation.

<table><tr><td>VCC</td><td>CS#</td><td>SCLK</td></tr></table>

## ERASE AND PROGRAMMING PERFORMANCE

<table><tr><td>PARAMETER</td><td>Min.</td><td>TYP. (1)</td><td>Max. (2)</td><td>UNIT</td></tr><tr><td>Write Status Register Cycle Time</td><td></td><td>5</td><td>40</td><td>ms</td></tr><tr><td>Sector erase Time</td><td></td><td>60</td><td>300</td><td>ms</td></tr><tr><td>Block erase Time</td><td></td><td>0.7</td><td>2</td><td>s</td></tr><tr><td>Chip Erase Time</td><td></td><td>3.5</td><td>7.5</td><td>s</td></tr><tr><td>Byte Program Time (via page program command)</td><td></td><td>9</td><td>300</td><td>us</td></tr><tr><td>Page Program Time</td><td></td><td>1.4</td><td>5</td><td>ms</td></tr><tr><td>Erase/Program Cycle</td><td>100,000</td><td></td><td></td><td>cycles</td></tr></table>

## Note:

1. Typical program and erase time assumes the following conditions: $2 5 ^ { \circ } C , 3 . 3 V ,$ and checker board pattern.

2. Under worst conditions of $8 5 ^ { \circ } C$ and 2.7V.

3. System-level overhead is the time required to execute the first-bus-cycle sequence for the programming command.

## DATA RETENTION

<table><tr><td>PARAMETER</td><td>Condition</td><td>Min.</td><td>Max.</td><td>UNIT</td></tr><tr><td>Data retention</td><td>55°C</td><td>20</td><td></td><td>years</td></tr></table>

## LATCH-UP CHARACTERISTICS

<table><tr><td></td><td>MIN.</td><td>MAX.</td></tr><tr><td>Input Voltage with respect to GND on all power pins, SI, CS#</td><td>-1.0V</td><td>2 VCCmax</td></tr><tr><td>Input Voltage with respect to GND on SO</td><td>-1.0V</td><td>VCC + 1.0V</td></tr><tr><td>Current</td><td>-100mA</td><td>+100mA</td></tr><tr><td colspan="3">Includes all pins except VCC. Test conditions: VCC = 3.0V, one pin at a time.</td></tr></table>

## ORDERING INFORMATION

<table><tr><td>PART NO.</td><td>CLOCK (MHz)</td><td>OPERATING CURRENT(mA)</td><td>STANDBY CURRENT(uA)</td><td>Temperature</td><td>PACKAGE</td><td>Remark</td></tr><tr><td>MX25L4006EM1I-12G</td><td>86</td><td>12</td><td>10</td><td>-40~85°C</td><td>8-SOP (150mil)</td><td>RoHS Compliant</td></tr><tr><td>MX25L4006EM2I-12G</td><td>86</td><td>12</td><td>10</td><td>-40~85°C</td><td>8-SOP (200mil)</td><td>RoHS Compliant</td></tr><tr><td>MX25L4006EPI-12G</td><td>86</td><td>12</td><td>10</td><td>-40~85°C</td><td>8-PDIP (300mil)</td><td>RoHS Compliant</td></tr><tr><td>MX25L4006EZNI-12G</td><td>86</td><td>12</td><td>10</td><td>-40~85°C</td><td>8-land WSON (6x5mm)</td><td>RoHS Compliant</td></tr><tr><td>MX25L4006EZUI-12G</td><td>86</td><td>12</td><td>10</td><td>-40~85°C</td><td>8-USON (2x3x0.6mm)</td><td>RoHS Compliant</td></tr></table>

## PART NAME DESCRIPTION

![](images/dc86a15777210038baef70e9b8704d9c744094ae15afa6b3f603ec674dc5089e.jpg)

## PACKAGE INFORMATION

Title: Package Outline for SOP 8L (150MIL)

![](images/a3dd4dc9d4cc05789425787de6a8d247bbc2ae0e9533a60cd8c64f5e4f15d0ee.jpg)

![](images/d6d157fb4511255d842bc2b3fb40f6f8c2729c5d7100e98d365bb2be4483fabc.jpg)

![](images/a8dc7533eca4a9cb46ebcdc13a59266f192b36c416a02905964cb134f31813eb.jpg)

Dimensions (inch dimensions are derived from the original mm dimensions)

<table><tr><td colspan="2">UNIT\SYMBOL</td><td>A</td><td>A1</td><td>A2</td><td>b</td><td>C</td><td>D</td><td>E</td><td>E1</td><td>e</td><td>L</td><td>L1</td><td>S</td><td> $\Theta$ </td></tr><tr><td rowspan="3">mm</td><td>Min.</td><td>--</td><td>0.10</td><td>1.35</td><td>0.36</td><td>0.15</td><td>4.77</td><td>5.80</td><td>3.80</td><td></td><td>0.46</td><td>0.85</td><td>0.41</td><td>0</td></tr><tr><td>Nom.</td><td>---</td><td>0.15</td><td>1.45</td><td>0.41</td><td>0.20</td><td>4.90</td><td>5.99</td><td>3.90</td><td>1.27</td><td>0.66</td><td>1.05</td><td>0.54</td><td>5</td></tr><tr><td>Max.</td><td>1.75</td><td>0.20</td><td>1.55</td><td>0.51</td><td>0.25</td><td>5.03</td><td>6.20</td><td>4.00</td><td></td><td>0.86</td><td>1.25</td><td>0.67</td><td>8</td></tr><tr><td rowspan="3">Inch</td><td>Min.</td><td>---</td><td>0.004</td><td>0.053</td><td>0.014</td><td>0.006</td><td>0.188</td><td>0.228</td><td>0.150</td><td></td><td>0.018</td><td>0.033</td><td>0.016</td><td>0</td></tr><tr><td>Nom.</td><td>---</td><td>0.006</td><td>0.057</td><td>0.016</td><td>0.008</td><td>0.193</td><td>0.236</td><td>0.154</td><td>0.050</td><td>0.026</td><td>0.041</td><td>0.021</td><td>5</td></tr><tr><td>Max.</td><td>0.069</td><td>0.008</td><td>0.061</td><td>0.020</td><td>0.010</td><td>0.198</td><td>0.244</td><td>0.158</td><td></td><td>0.034</td><td>0.049</td><td>0.026</td><td>8</td></tr></table>

<table><tr><td rowspan="2">DWG.NO.</td><td rowspan="2">REVISION</td><td colspan="3">REFERENCE</td><td rowspan="2">ISSUE DATE</td></tr><tr><td>JEDEC</td><td>EIAJ</td><td></td></tr><tr><td>6110-1401</td><td>6</td><td>MS-012</td><td></td><td></td><td>11-26-&#x27;03</td></tr></table>

Doc. Title: Package Outline for SOP 8L 200MIL (official name - 209MIL)

![](images/83f3394945dfd98ab0919a253dd7c3b889d0e82c843b35e9f4c2a4d23b411805.jpg)

![](images/f8e4986d842dd982391b1a2f3f7a5d351a68ce17e896c62cee27e0131b5d2461.jpg)

![](images/73882de446207daba70138da0be7e90e7aa2ffc3d7edd1d3e80ad9e3b32c6a3e.jpg)

![](images/02174d9db801b3cce983102a3dff90bc1d5fe163e3ace84ae9333a999b608d9e.jpg)

Dimensions (inch dimensions are derived from the original mm dimensions)

<table><tr><td colspan="2">UNIT\SYMMBOL</td><td>A</td><td>A1</td><td>A2</td><td>b</td><td>C</td><td>D</td><td>E</td><td>E1</td><td>e</td><td>L</td><td>L1</td><td>S</td><td> $\ominus$ </td></tr><tr><td rowspan="3">mm</td><td>Min.</td><td>---</td><td>0.05</td><td>1.70</td><td>0.36</td><td>0.19</td><td>5.13</td><td>7.70</td><td>5.18</td><td>---</td><td>0.50</td><td>1.21</td><td>0.62</td><td>0</td></tr><tr><td>Nom.</td><td>---</td><td>0.15</td><td>1.80</td><td>0.41</td><td>0.20</td><td>5.23</td><td>7.90</td><td>5.28</td><td>1.27</td><td>0.65</td><td>1.31</td><td>0.74</td><td>5</td></tr><tr><td>Max.</td><td>2.16</td><td>0.20</td><td>1.91</td><td>0.51</td><td>0.25</td><td>5.33</td><td>8.10</td><td>5.38</td><td>---</td><td>0.80</td><td>1.41</td><td>0.88</td><td>8</td></tr><tr><td rowspan="3">Inch</td><td>Min.</td><td>---</td><td>0.002</td><td>0.067</td><td>0.014</td><td>0.007</td><td>0.202</td><td>0.303</td><td>0.204</td><td>---</td><td>0.020</td><td>0.048</td><td>0.024</td><td>0</td></tr><tr><td>Nom.</td><td>---</td><td>0.006</td><td>0.071</td><td>0.016</td><td>0.008</td><td>0.206</td><td>0.311</td><td>0.208</td><td>0.050</td><td>0.026</td><td>0.052</td><td>0.029</td><td>5</td></tr><tr><td>Max.</td><td>0.085</td><td>0.008</td><td>0.075</td><td>0.020</td><td>0.010</td><td>0.210</td><td>0.319</td><td>0.212</td><td>---</td><td>0.031</td><td>0.056</td><td>0.035</td><td>8</td></tr></table>

<table><tr><td rowspan="2">Dwg. No.</td><td rowspan="2">Revision</td><td colspan="4">Reference</td></tr><tr><td>JEDEC</td><td>EIAJ</td><td></td><td></td></tr><tr><td>6110-1406</td><td>2</td><td></td><td></td><td></td><td></td></tr></table>

Title: Package Outline for PDIP 8L (300MIL)  
![](images/a1ce310391a9938d35e3f63441ac926ff43bedbe1f6a142411f6f95d9b9695b5.jpg)

![](images/3cbd67402c05b5437b0f2ca553ab6366e440d87701b85bbd0f60ab5a7c758cad.jpg)

![](images/eec9c7e9931828ed1ffc90e6096eca4844b6a89e9ec0ba5e9f5bedca99a17bcb.jpg)

Dimensions (inch dimensions are derived from the original mm dimensions)

<table><tr><td colspan="2">UNIT\SYMBOL</td><td>A</td><td>A1</td><td>A2</td><td>b</td><td>b1</td><td>C</td><td>D</td><td>E</td><td>E1</td><td>e</td><td>eB</td><td>L</td><td>S</td></tr><tr><td rowspan="3">mm</td><td>Min.</td><td>--</td><td>0.38</td><td>3.18</td><td>0.36</td><td>1.14</td><td>0.20</td><td>9.02</td><td>7.62</td><td>6.22</td><td>--</td><td>7.87</td><td>2.92</td><td>0.76</td></tr><tr><td>Nom.</td><td>--</td><td>---</td><td>3.30</td><td>0.46</td><td>1.52</td><td>0.25</td><td>9.27</td><td>7.87</td><td>6.35</td><td>2.54</td><td>8.89</td><td>3.30</td><td>1.14</td></tr><tr><td>Max.</td><td>5.33</td><td>---</td><td>3.43</td><td>0.56</td><td>1.78</td><td>0.36</td><td>10.16</td><td>8.13</td><td>6.48</td><td>--</td><td>9.53</td><td>3.81</td><td>1.52</td></tr><tr><td rowspan="3">Inch</td><td>Min.</td><td>---</td><td>0.015</td><td>0.125</td><td>0.014</td><td>0.045</td><td>0.008</td><td>0.355</td><td>0.300</td><td>0.245</td><td>--</td><td>0.310</td><td>0.115</td><td>0.030</td></tr><tr><td>Nom.</td><td>---</td><td>---</td><td>0.130</td><td>0.018</td><td>0.060</td><td>0.010</td><td>0.365</td><td>0.310</td><td>0.250</td><td>0.100</td><td>0.350</td><td>0.130</td><td>0.045</td></tr><tr><td>Max.</td><td>0.210</td><td>---</td><td>0.135</td><td>0.022</td><td>0.070</td><td>0.014</td><td>0.400</td><td>0.320</td><td>0.255</td><td>--</td><td>0.375</td><td>0.150</td><td>0.060</td></tr></table>

<table><tr><td rowspan="2">DWG.NO.</td><td rowspan="2">REVISION</td><td colspan="3">REFERENCE</td><td rowspan="2">ISSUE DATE</td></tr><tr><td>JEDEC</td><td>EIAJ</td><td></td></tr><tr><td>6110-0201</td><td>6</td><td>MS-001</td><td></td><td></td><td>09-01-&#x27;06</td></tr></table>

## Title: Package Outline for WSON 8L (6x5x0.8MM, LEAD PITCH 1.27MM)

![](images/144a3ad1ce8aca3cbbe7ec4284b0ad44ab5d3be787b73c6ac572e1b6aeed863b.jpg)  
TOP VIEW

![](images/cd02bd8344c480b2b14b483ef1ed7a19705130653c127fd40cc1b6014312b267.jpg)  
SIDE VIEW

![](images/9f2c93ad8271a0e2acd6fd52375437c6306f2806f5ad545fda48a7612f8ad79c.jpg)

## BOTTOM VIEW

Dimensions (inch dimensions are derived from the original mm dimensions)

\*1 : This package has exposed metal pad underneath the package , it can't contact to metal trace or pad on board

\*2 : The exposed pad size must not violate the min. metal separtion requirement, 0.2mm with terminals.

<table><tr><td colspan="2">UNIT\SYMBOL</td><td>A</td><td>A1</td><td>A2</td><td>b</td><td>D</td><td>D1</td><td>E</td><td>E1</td><td>L</td><td>e</td><td>y</td></tr><tr><td rowspan="3">mm</td><td>Min.</td><td>0.70</td><td>--</td><td>--</td><td>0.35</td><td>5.90</td><td>3.30</td><td>4.90</td><td>3.90</td><td>0.50</td><td>--</td><td>0.00</td></tr><tr><td>Nom.</td><td>--</td><td>--</td><td>0.20</td><td>0.40</td><td>6.00</td><td>3.40</td><td>5.00</td><td>4.00</td><td>0.60</td><td>1.27</td><td>--</td></tr><tr><td>Max.</td><td>0.80</td><td>0.05</td><td>--</td><td>0.48</td><td>6.10</td><td>3.50</td><td>5.10</td><td>4.10</td><td>0.75</td><td>--</td><td>0.08</td></tr><tr><td rowspan="3">Inch</td><td>Min.</td><td>0.028</td><td>--</td><td>--</td><td>0.014</td><td>0.232</td><td>0.129</td><td>0.193</td><td>0.154</td><td>0.020</td><td>--</td><td>0.00</td></tr><tr><td>Nom.</td><td>--</td><td>--</td><td>0.008</td><td>0.016</td><td>0.236</td><td>0.134</td><td>0.197</td><td>0.157</td><td>0.024</td><td>0.05</td><td>--</td></tr><tr><td>Max.</td><td>0.032</td><td>0.002</td><td>--</td><td>0.019</td><td>0.240</td><td>0.138</td><td>0.201</td><td>0.161</td><td>0.030</td><td>--</td><td>0.003</td></tr></table>

<table><tr><td rowspan="2">DWG.NO.</td><td rowspan="2">REVISION</td><td colspan="3">REFERENCE</td><td rowspan="2">ISSUE DATE</td></tr><tr><td>JEDEC</td><td>EIAJ</td><td></td></tr><tr><td>6110-3401</td><td>4</td><td>MO-220</td><td></td><td></td><td>2007/09/20</td></tr></table>

Doc. Title: Package Outline for USON 8L (2x3x0.6MM, LEAD PITCH 0.5MM)

![](images/8220fdd87d8d8da4f599b153b506c36b6e1bff9014dfe6af9235224795c17c50.jpg)  
TOP VIEW

![](images/9878a8086c65db0cecba7e43db312647c6f0f73bbe567d469ddf3b9120aac2e2.jpg)  
BOTTOM VIEW

![](images/56769291fc480bda1e4f229cb4afc2739dcf82b0858e02c7717c8d8c8b69f5da.jpg)

Dimensions (inch dimensions are derived from the original mm dimensions)

\*1: This package has exposed metal pad underneath the package , it can't contact to metal trace or pad on board. \*2: The exposed pad size must not violate the min. metal separtion requirement, 0.2mm with terminals.

<table><tr><td colspan="2">UNIT\SYMBOL</td><td>A</td><td>A1</td><td>A2</td><td>A3</td><td>b</td><td>D</td><td>D1</td><td>E</td><td>E1</td><td>e</td><td>L</td><td>L1</td><td>L3</td></tr><tr><td rowspan="3">mm</td><td>Min.</td><td>0.50</td><td>0</td><td>--</td><td>--</td><td>0.20</td><td>1.90</td><td>1.50</td><td>2.90</td><td>0.10</td><td>--</td><td>0.40</td><td>--</td><td>0.30</td></tr><tr><td>Nom.</td><td>0.55</td><td>0.035</td><td>0.40</td><td>0.152</td><td>0.25</td><td>2.00</td><td>1.60</td><td>3.00</td><td>0.20</td><td>0.50</td><td>0.45</td><td>--</td><td>--</td></tr><tr><td>Max.</td><td>0.60</td><td>0.05</td><td>0.425</td><td>--</td><td>0.30</td><td>2.10</td><td>1.70</td><td>3.10</td><td>0.30</td><td>--</td><td>0.50</td><td>0.15</td><td>--</td></tr><tr><td rowspan="3">Inch</td><td>Min.</td><td>0.020</td><td>0</td><td>--</td><td>--</td><td>0.008</td><td>0.075</td><td>0.059</td><td>0.114</td><td>0.004</td><td>--</td><td>0.016</td><td>--</td><td>0.012</td></tr><tr><td>Nom.</td><td>0.022</td><td>0.0014</td><td>0.016</td><td>0.0060</td><td>0.010</td><td>0.079</td><td>0.063</td><td>0.118</td><td>0.008</td><td>0.020</td><td>0.018</td><td>--</td><td>--</td></tr><tr><td>Max.</td><td>0.024</td><td>0.002</td><td>0.0167</td><td>--</td><td>0.012</td><td>0.083</td><td>0.067</td><td>0.122</td><td>0.012</td><td>--</td><td>0.020</td><td>0.006</td><td>--</td></tr></table>

<table><tr><td rowspan="2">Dwg. No.</td><td rowspan="2">Revision</td><td colspan="4">Reference</td></tr><tr><td>JEDEC</td><td>EIAJ</td><td></td><td></td></tr><tr><td>6110-3602</td><td>2</td><td>MO-252</td><td></td><td></td><td></td></tr></table>

## REVISION HISTORY

<table><tr><td>Revision No.</td><td>Description</td><td>Page</td><td>Date</td></tr><tr><td rowspan="7">0.01</td><td>1. Modified &quot;Initial Delivery State&quot; description</td><td>P27</td><td>MAY/19/2010</td></tr><tr><td>2. Modified OTP Capable data from 1 to 0</td><td>P21</td><td></td></tr><tr><td>3. Revised Vcc Supply Minimum Voltage Address Bits</td><td>P21</td><td></td></tr><tr><td>4. Changed wording from DMC to SFDP</td><td>P4,8,11,19</td><td></td></tr><tr><td>5. Changed title from &quot;Advanced Information&quot; to &quot;Preliminary&quot;</td><td>P4</td><td></td></tr><tr><td>6. Corrected Max. Write Status Register Cycle Time</td><td>P40</td><td></td></tr><tr><td>7. Revised SFDP sequence description</td><td>P19</td><td></td></tr><tr><td rowspan="3">1.0</td><td>1. Removed Preliminary</td><td>P4</td><td>JUL/02/2010</td></tr><tr><td>2. Removed SFDP sequence description &amp; content table</td><td>P4,8,11,19</td><td></td></tr><tr><td>3. Removed Write Status Register Cycle Time in notes</td><td>P23,37</td><td></td></tr><tr><td rowspan="5">1.1</td><td>1. Added CS# rising and falling time description</td><td>P8,23</td><td>OCT/26/2010</td></tr><tr><td>2. Modified tW from 10(typ.)/100(max.) to 5(typ.)/40(max.)</td><td>P23,37</td><td></td></tr><tr><td>3. Added tSE(max.): 300ms</td><td>P23,37</td><td></td></tr><tr><td>4. Revised clock time to 86MHz</td><td>P38,39</td><td></td></tr><tr><td>5. Removed note 2</td><td>P13</td><td></td></tr><tr><td rowspan="3">1.2</td><td>1. Modified tVSL from 10us(min.) to 200us(min.)</td><td>P24</td><td>MAR/21/2011</td></tr><tr><td>2. Modified description for RoHS compliance</td><td>P4,38,39</td><td></td></tr><tr><td>3. Added 8-USON package</td><td>P4,5,38,39,44</td><td></td></tr></table>

Except for customized products which has been expressly identified in the applicable agreement, Macronix's products are designed, developed, and/or manufactured for ordinary business, industrial, personal, and/or household applications only, and not for use in any applications which may, directly or indirectly, cause death, personal injury, or severe property damages. In the event Macronix products are used in contradicted to their target usage above, the buyer shall take any and all actions to ensure said Macronix's product qualified for its actual use in accordance with the applicable laws and regulations; and Macronix as well as it’s suppliers and/or distributors shall be released from any and all liability arisen therefrom.

Copyright© Macronix International Co., Ltd. 2010\~2011. All rights reserved.

Macronix, MXIC, MXIC Logo, MX Logo, Integrated Solutions Provider, NBit, NBiit, Macronix NBit, eLiteFlash, XtraROM, Phines, BE-SONOS, KSMC, Kingtech, MXSMIO, Macronix vEE are trademarks or registered trademarks of Macronix International Co., Ltd. The names and brands of other companies are for identification purposes only and may be claimed as the property of the respective companies.

For the contact and order information, please visit Macronix’s Web site at: http://www.macronix.com