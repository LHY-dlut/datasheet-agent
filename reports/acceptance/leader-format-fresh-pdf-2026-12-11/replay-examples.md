# 冻结事实的格式回放

只检查展示和结构保真，不代表回答质量提升。

## M01

### 修改前

### What is the target device's maximum ADC conversion resolution in bits?
- **ADS1115 · What is the target device's maximum ADC conversion resolution in bits?** 16 bits (ADS1115 ADC conversion resolution; no separate Max rating in the device comparison table).；来源 ADS1115.pdf，第 3 页
- **MCP3008 · What is the target device's maximum ADC conversion resolution in bits?** MCP3008: 10 bits (maximum ADC conversion resolution).；来源 MCP3008.pdf，第 1 页
- **MCP3421 · What is the target device's maximum ADC conversion resolution in bits?** 18 bits (maximum ADC conversion resolution).；条件 MCP3421 configured for 3.75 samples/s (S1:S0 = 11).；来源 MCP3421.pdf，第 1 页；MCP3421.pdf，第 16 页

### What digital interface protocol does the target device use?
- **ADS1115 · What digital interface protocol does the target device use?** I²C (ADS1115 digital interface).；来源 ADS1115.pdf，第 3 页
- **MCP3008 · What digital interface protocol does the target device use?** MCP3008: SPI-compatible serial interface.；来源 MCP3008.pdf，第 1 页
- **MCP3421 · What digital interface protocol does the target device use?** Two-wire I²C-compatible serial interface.；来源 MCP3421.pdf，第 1 页

### 修改后

## 不可直接比较

### What is the target device's maximum ADC conversion resolution in bits?
工况、单位、数值属性或可比条件未统一，分别列示：
- **ADS1115 · What is the target device's maximum ADC conversion resolution in bits?** 16 bits (ADS1115 ADC conversion resolution; no separate Max rating in the device comparison table).；厂家未注明；来源 ADS1115.pdf，第 3 页
- **MCP3008 · What is the target device's maximum ADC conversion resolution in bits?** MCP3008: 10 bits (maximum ADC conversion resolution).；厂家未注明；来源 MCP3008.pdf，第 1 页
- **MCP3421 · What is the target device's maximum ADC conversion resolution in bits?** 18 bits (maximum ADC conversion resolution).；厂家未注明；条件 MCP3421 configured for 3.75 samples/s (S1:S0 = 11).；来源 MCP3421.pdf，第 1 页；MCP3421.pdf，第 16 页

### What digital interface protocol does the target device use?
工况、单位、数值属性或可比条件未统一，分别列示：
- **ADS1115 · What digital interface protocol does the target device use?** I²C (ADS1115 digital interface).；厂家未注明；来源 ADS1115.pdf，第 3 页
- **MCP3008 · What digital interface protocol does the target device use?** MCP3008: SPI-compatible serial interface.；厂家未注明；来源 MCP3008.pdf，第 1 页
- **MCP3421 · What digital interface protocol does the target device use?** Two-wire I²C-compatible serial interface.；厂家未注明；来源 MCP3421.pdf，第 1 页

## M02

### 修改前

### Is TMP117 an analog-output temperature sensor or a temperature sensor with a digital serial interface?
- **TMP117 · Is TMP117 an analog-output temperature sensor or a temperature sensor with a digital serial interface?** TMP117 是数字输出温度传感器，不是模拟输出温度传感器；来源 TMP117.pdf，第 11 页

### What temperature measurement output or serial interface does TMP117 provide?
- **TMP117 · What temperature measurement output or serial interface does TMP117 provide?** TMP117 通过兼容 I²C 和 SMBus 的双线串行接口提供温度读数。只读温度寄存器（0x00）以 16 位二进制补码保存最近一次转换结果，分辨率为 0.0078125 °C/LSB；条件 复位后，在首次转换（含平均处理）完成前，温度寄存器读数为 −256 °C，不代表测量结果。；来源 TMP117.pdf，第 11 页；TMP117.pdf，第 26 页

### Is LM75B an analog-output temperature sensor or a temperature sensor with a digital serial interface?
- **LM75B · Is LM75B an analog-output temperature sensor or a temperature sensor with a digital serial interface?** The LM75B is a digital temperature sensor with a serial interface, not an analog-output temperature sensor.；来源 LM75B.pdf，第 1 页

### What temperature measurement output or serial interface does LM75B provide?
- **LM75B · What temperature measurement output or serial interface does LM75B provide?** Temperature readings are available from the Temp register over a two-wire I²C serial interface. Readings use an 11-bit two’s-complement format with 0.125 °C resolution.；来源 LM75B.pdf，第 1 页；LM75B.pdf，第 5 页

### What is the name and output type of LM75B’s separate overtemperature output?
- **LM75B · What is the name and output type of LM75B’s separate overtemperature output?** OS (Overtemperature Shutdown) is a separate open-drain output.；来源 LM75B.pdf，第 5 页

### Is MCP9700B an analog-output temperature sensor or a temperature sensor with a digital serial interface?
- **MCP9700 · Is MCP9700B an analog-output temperature sensor or a temperature sensor with a digital serial interface?** MCP9700B is an analog-output temperature sensor, not a digital serial-interface sensor.；来源 MCP9700.pdf，第 1 页；MCP9700.pdf，第 9 页

### What temperature measurement output or serial interface does MCP9700B provide?
- **MCP9700 · What temperature measurement output or serial interface does MCP9700B provide?** MCP9700B provides a linear analog voltage on its VOUT pin, with a typical slope of 10.0 mV/°C and a typical 0°C output of 500 mV.；来源 MCP9700.pdf，第 1 页；MCP9700.pdf，第 9 页；MCP9700.pdf，第 10 页

### 修改后

## 逐项结果

### Is TMP117 an analog-output temperature sensor or a temperature sensor with a digital serial interface?
- **TMP117 · Is TMP117 an analog-output temperature sensor or a temperature sensor with a digital serial interface?** TMP117 是数字输出温度传感器，不是模拟输出温度传感器；厂家未注明；来源 TMP117.pdf，第 11 页

### What temperature measurement output or serial interface does TMP117 provide?
- **TMP117 · What temperature measurement output or serial interface does TMP117 provide?** TMP117 通过兼容 I²C 和 SMBus 的双线串行接口提供温度读数。只读温度寄存器（0x00）以 16 位二进制补码保存最近一次转换结果，分辨率为 0.0078125 °C/LSB；厂家未注明；条件 复位后，在首次转换（含平均处理）完成前，温度寄存器读数为 −256 °C，不代表测量结果。；来源 TMP117.pdf，第 11 页；TMP117.pdf，第 26 页

### Is LM75B an analog-output temperature sensor or a temperature sensor with a digital serial interface?
- **LM75B · Is LM75B an analog-output temperature sensor or a temperature sensor with a digital serial interface?** The LM75B is a digital temperature sensor with a serial interface, not an analog-output temperature sensor.；厂家未注明；来源 LM75B.pdf，第 1 页

### What temperature measurement output or serial interface does LM75B provide?
- **LM75B · What temperature measurement output or serial interface does LM75B provide?** Temperature readings are available from the Temp register over a two-wire I²C serial interface. Readings use an 11-bit two’s-complement format with 0.125 °C resolution.；厂家未注明；来源 LM75B.pdf，第 1 页；LM75B.pdf，第 5 页

### What is the name and output type of LM75B’s separate overtemperature output?
- **LM75B · What is the name and output type of LM75B’s separate overtemperature output?** OS (Overtemperature Shutdown) is a separate open-drain output.；厂家未注明；来源 LM75B.pdf，第 5 页

### Is MCP9700B an analog-output temperature sensor or a temperature sensor with a digital serial interface?
- **MCP9700 · Is MCP9700B an analog-output temperature sensor or a temperature sensor with a digital serial interface?** MCP9700B is an analog-output temperature sensor, not a digital serial-interface sensor.；厂家未注明；来源 MCP9700.pdf，第 1 页；MCP9700.pdf，第 9 页

### What temperature measurement output or serial interface does MCP9700B provide?
- **MCP9700 · What temperature measurement output or serial interface does MCP9700B provide?** MCP9700B provides a linear analog voltage on its VOUT pin, with a typical slope of 10.0 mV/°C and a typical 0°C output of 500 mV.；厂家未注明；来源 MCP9700.pdf，第 1 页；MCP9700.pdf，第 9 页；MCP9700.pdf，第 10 页

## M03

### 修改前

### What is the minimum recommended single-supply operating voltage, not the absolute maximum rating?
- **OPA188 · What is the minimum recommended single-supply operating voltage, not the absolute maximum rating?** 4 V (Min, recommended single-supply operating voltage).；The functional-mode description separately states that the device operates above 4.5 V; this differs from the specified 4 V lower limit.；来源 OPA188.pdf，第 25 页；OPA188.pdf，第 19 页
- **OPA211 · What is the minimum recommended single-supply operating voltage, not the absolute maximum rating?** 4.5 V (Min), recommended single-supply operating voltage for OPA211.；来源 OPA211.pdf，第 6 页；OPA211.pdf，第 1 页

### What is the maximum recommended single-supply operating voltage, not the absolute maximum rating?
- **OPA188 · What is the maximum recommended single-supply operating voltage, not the absolute maximum rating?** 36 V (Max, recommended single-supply operating voltage).；来源 OPA188.pdf，第 4 页；OPA188.pdf，第 25 页
- **OPA211 · What is the maximum recommended single-supply operating voltage, not the absolute maximum rating?** 36 V (Max), recommended single-supply operating voltage for OPA211.；来源 OPA211.pdf，第 6 页；OPA211.pdf，第 1 页

### What is the intersection of the two recommended single-supply operating voltage ranges?
- **OPA188、OPA211 · What is the intersection of the two recommended single-supply operating voltage ranges?** 共同范围 / common range：4.5–36 V；来源 OPA188.pdf，第 25 页；OPA188.pdf，第 19 页；OPA188.pdf，第 4 页；OPA211.pdf，第 6 页；OPA211.pdf，第 1 页

### 修改后

## 不可直接比较

### What is the minimum recommended single-supply operating voltage, not the absolute maximum rating?
工况、单位、数值属性或可比条件未统一，分别列示：
- **OPA188 · What is the minimum recommended single-supply operating voltage, not the absolute maximum rating?** 4 V (Min, recommended single-supply operating voltage).；The functional-mode description separately states that the device operates above 4.5 V; this differs from the specified 4 V lower limit.；厂家未注明；来源 OPA188.pdf，第 25 页；OPA188.pdf，第 19 页
- **OPA211 · What is the minimum recommended single-supply operating voltage, not the absolute maximum rating?** 4.5 V (Min), recommended single-supply operating voltage for OPA211.；厂家未注明；来源 OPA211.pdf，第 6 页；OPA211.pdf，第 1 页

### What is the maximum recommended single-supply operating voltage, not the absolute maximum rating?
工况、单位、数值属性或可比条件未统一，分别列示：
- **OPA188 · What is the maximum recommended single-supply operating voltage, not the absolute maximum rating?** 36 V (Max, recommended single-supply operating voltage).；厂家未注明；来源 OPA188.pdf，第 4 页；OPA188.pdf，第 25 页
- **OPA211 · What is the maximum recommended single-supply operating voltage, not the absolute maximum rating?** 36 V (Max), recommended single-supply operating voltage for OPA211.；厂家未注明；来源 OPA211.pdf，第 6 页；OPA211.pdf，第 1 页

## 逐项结果

### What is the intersection of the two recommended single-supply operating voltage ranges?
- **OPA188、OPA211 · What is the intersection of the two recommended single-supply operating voltage ranges?** 共同范围 / common range：4.5–36 V；厂家未注明；来源 OPA188.pdf，第 25 页；OPA188.pdf，第 19 页；OPA188.pdf，第 4 页；OPA211.pdf，第 6 页；OPA211.pdf，第 1 页

## M04

### 修改前

### For the requested model, what slew rate does the datasheet highlight? Label the value with the model designation, include the units, and preserve any test conditions explicitly associated with that value. Do not substitute gain bandwidth for slew rate.
- **OPA620 · For the requested model, what slew rate does the datasheet highlight? Label the value with the model designation, include the units, and preserve any test conditions explicitly associated with that value. Do not substitute gain bandwidth for slew rate.** OPA620 slew rate: 190 V/µs (Typ).；条件 V_S = 5.5 V, G = +1, 4 V step.；来源 OPA620.pdf，第 1 页；OPA620.pdf，第 7 页
- **TLV9062 · For the requested model, what slew rate does the datasheet highlight? Label the value with the model designation, include the units, and preserve any test conditions explicitly associated with that value. Do not substitute gain bandwidth for slew rate.** TLV9062 slew rate: 6.5 V/µs (typical).；条件 V_S = 5 V; G = +1 (unity gain).；T_A = 25 °C; R_L = 10 kΩ connected to V_S/2; V_CM = V_OUT = V_S/2.；来源 TLV9061.pdf，第 24 页；TLV9061.pdf，第 13 页

### 尚未核实或不适用
- **OPA2591 · For the requested model, what slew rate does the datasheet highlight? Label the value with the model designation, include the units, and preserve any test conditions explicitly associated with that value. Do not substitute gain bandwidth for slew rate.** 查证失败；模型未返回唯一的计划查询项，尚未完成查证

### 修改后

## 不可直接比较

### For the requested model, what slew rate does the datasheet highlight? Label the value with the model designation, include the units, and preserve any test conditions explicitly associated with that value. Do not substitute gain bandwidth for slew rate.
工况、单位、数值属性或可比条件未统一，分别列示：
- **OPA620 · For the requested model, what slew rate does the datasheet highlight? Label the value with the model designation, include the units, and preserve any test conditions explicitly associated with that value. Do not substitute gain bandwidth for slew rate.** OPA620 slew rate: 190 V/µs (Typ).；厂家未注明；条件 V_S = 5.5 V, G = +1, 4 V step.；来源 OPA620.pdf，第 1 页；OPA620.pdf，第 7 页
- **TLV9062 · For the requested model, what slew rate does the datasheet highlight? Label the value with the model designation, include the units, and preserve any test conditions explicitly associated with that value. Do not substitute gain bandwidth for slew rate.** TLV9062 slew rate: 6.5 V/µs (typical).；厂家未注明；条件 V_S = 5 V; G = +1 (unity gain).；T_A = 25 °C; R_L = 10 kΩ connected to V_S/2; V_CM = V_OUT = V_S/2.；来源 TLV9061.pdf，第 24 页；TLV9061.pdf，第 13 页

## 未完成或不适用
- **OPA2591 · For the requested model, what slew rate does the datasheet highlight? Label the value with the model designation, include the units, and preserve any test conditions explicitly associated with that value. Do not substitute gain bandwidth for slew rate.** 查证失败；模型未返回唯一的计划查询项，尚未完成查证；厂家未注明

## M05

### 修改前

### What is the LM2596 converter topology?
- **LM2596 · What is the LM2596 converter topology?** The LM2596 is a nonsynchronous step-down (buck) DC-DC switching regulator.；来源 LM2596.pdf，第 11 页

### What is the TPS63020 converter topology?
- **TPS63020 · What is the TPS63020 converter topology?** TPS63020 is a single-inductor, non-inverting synchronous buck-boost converter with four internal N-channel MOSFETs.；来源 TPS63020.pdf，第 13 页；TPS63020.pdf，第 8 页

### In boost mode, what output load current capability is documented, under what stated conditions, and is it an up-to figure or an explicit guarantee?
- **TPS63020 · In boost mode, what output load current capability is documented, under what stated conditions, and is it an up-to figure or an explicit guarantee?** Up to 2 A of output load current in boost mode.；This is an up-to capability figure, not an explicitly guaranteed minimum load capability.；条件 The 2 A feature is listed for VIN > 2.5 V and VOUT = 3.3 V; the feature itself does not specify a mode.；来源 TPS63020.pdf，第 13 页；TPS63020.pdf，第 1 页

### In buck mode, what output load current capability is documented, under what stated conditions, and is it an up-to figure or an explicit guarantee?
- **TPS63020 · In buck mode, what output load current capability is documented, under what stated conditions, and is it an up-to figure or an explicit guarantee?** Up to 4 A of output load current in buck mode.；This is an up-to capability figure, not an explicitly guaranteed minimum load capability or a rating derived from the switch current limit.；条件 The up-to statement gives no specific VIN or VOUT. The TPS63020 typical curve shows approximately 4 A at VIN = 5.4 V and VOUT = 4.5 V.；来源 TPS63020.pdf，第 13 页；TPS63020.pdf，第 7 页

### 尚未核实或不适用
- **LM2596 · What output load current capability is documented for the LM2596, under what operating mode and stated conditions, and how does the datasheet qualify the figure?** 查证失败；结果缺少本手册中已读取的完整证据或有效结论

### 修改后

## 逐项结果

### What is the LM2596 converter topology?
- **LM2596 · What is the LM2596 converter topology?** The LM2596 is a nonsynchronous step-down (buck) DC-DC switching regulator.；厂家未注明；来源 LM2596.pdf，第 11 页

### What is the TPS63020 converter topology?
- **TPS63020 · What is the TPS63020 converter topology?** TPS63020 is a single-inductor, non-inverting synchronous buck-boost converter with four internal N-channel MOSFETs.；厂家未注明；来源 TPS63020.pdf，第 13 页；TPS63020.pdf，第 8 页

### In boost mode, what output load current capability is documented, under what stated conditions, and is it an up-to figure or an explicit guarantee?
- **TPS63020 · In boost mode, what output load current capability is documented, under what stated conditions, and is it an up-to figure or an explicit guarantee?** Up to 2 A of output load current in boost mode.；This is an up-to capability figure, not an explicitly guaranteed minimum load capability.；厂家未注明；条件 The 2 A feature is listed for VIN > 2.5 V and VOUT = 3.3 V; the feature itself does not specify a mode.；来源 TPS63020.pdf，第 13 页；TPS63020.pdf，第 1 页

### In buck mode, what output load current capability is documented, under what stated conditions, and is it an up-to figure or an explicit guarantee?
- **TPS63020 · In buck mode, what output load current capability is documented, under what stated conditions, and is it an up-to figure or an explicit guarantee?** Up to 4 A of output load current in buck mode.；This is an up-to capability figure, not an explicitly guaranteed minimum load capability or a rating derived from the switch current limit.；厂家未注明；条件 The up-to statement gives no specific VIN or VOUT. The TPS63020 typical curve shows approximately 4 A at VIN = 5.4 V and VOUT = 4.5 V.；来源 TPS63020.pdf，第 13 页；TPS63020.pdf，第 7 页

## 未完成或不适用
- **LM2596 · What output load current capability is documented for the LM2596, under what operating mode and stated conditions, and how does the datasheet qualify the figure?** 查证失败；结果缺少本手册中已读取的完整证据或有效结论；厂家未注明

## M06

### 修改前

### What is the maximum CPU clock frequency for STM32F103RB, in MHz?
- **STM32F103RB · What is the maximum CPU clock frequency for STM32F103RB, in MHz?** 72 MHz (maximum CPU clock frequency for STM32F103RB).；来源 STM32F103RB.pdf，第 9 页；STM32F103RB.pdf，第 38 页

### What is the maximum CPU clock frequency for STM32F072RB, in MHz?
- **STM32F072RB · What is the maximum CPU clock frequency for STM32F072RB, in MHz?** 48 MHz (maximum CPU clock frequency for STM32F072RB).；来源 STM32F072RB.pdf，第 10 页

### What is the maximum CPU clock frequency for STM32G474RE, in MHz?
- **STM32G474RE · What is the maximum CPU clock frequency for STM32G474RE, in MHz?** 170 MHz (maximum CPU clock for STM32G474RE)；条件 Voltage scaling Range 1 Boost mode；来源 STM32G474RE.pdf，第 14 页；STM32G474RE.pdf，第 24 页

### What special operating mode, if any, does the source specify as required to reach the STM32G474RE maximum CPU clock? If none is specified, report that.
- **STM32G474RE · What special operating mode, if any, does the source specify as required to reach the STM32G474RE maximum CPU clock? If none is specified, report that.** Voltage scaling Range 1 Boost mode is required to reach the maximum CPU clock on the STM32G474RE.；来源 STM32G474RE.pdf，第 24 页

### What is the maximum CPU clock frequency for STM32C5A3ZG, in MHz?
- **STM32C5A3ZG · What is the maximum CPU clock frequency for STM32C5A3ZG, in MHz?** 144 MHz maximum CPU clock frequency for STM32C5A3ZG.；来源 STM32C5A3ZG.pdf，第 5 页

### 修改后

## 逐项结果

### What is the maximum CPU clock frequency for STM32F103RB, in MHz?
- **STM32F103RB · What is the maximum CPU clock frequency for STM32F103RB, in MHz?** 72 MHz (maximum CPU clock frequency for STM32F103RB).；厂家未注明；来源 STM32F103RB.pdf，第 9 页；STM32F103RB.pdf，第 38 页

### What is the maximum CPU clock frequency for STM32F072RB, in MHz?
- **STM32F072RB · What is the maximum CPU clock frequency for STM32F072RB, in MHz?** 48 MHz (maximum CPU clock frequency for STM32F072RB).；厂家未注明；来源 STM32F072RB.pdf，第 10 页

### What is the maximum CPU clock frequency for STM32G474RE, in MHz?
- **STM32G474RE · What is the maximum CPU clock frequency for STM32G474RE, in MHz?** 170 MHz (maximum CPU clock for STM32G474RE)；厂家未注明；条件 Voltage scaling Range 1 Boost mode；来源 STM32G474RE.pdf，第 14 页；STM32G474RE.pdf，第 24 页

### What special operating mode, if any, does the source specify as required to reach the STM32G474RE maximum CPU clock? If none is specified, report that.
- **STM32G474RE · What special operating mode, if any, does the source specify as required to reach the STM32G474RE maximum CPU clock? If none is specified, report that.** Voltage scaling Range 1 Boost mode is required to reach the maximum CPU clock on the STM32G474RE.；厂家未注明；来源 STM32G474RE.pdf，第 24 页

### What is the maximum CPU clock frequency for STM32C5A3ZG, in MHz?
- **STM32C5A3ZG · What is the maximum CPU clock frequency for STM32C5A3ZG, in MHz?** 144 MHz maximum CPU clock frequency for STM32C5A3ZG.；厂家未注明；来源 STM32C5A3ZG.pdf，第 5 页

## M07

### 修改前

### What is the documented total SRAM capacity for STM32F103RB specifically, rather than a family-wide value?
- **STM32F103RB · What is the documented total SRAM capacity for STM32F103RB specifically, rather than a family-wide value?** 20 Kbytes of total SRAM on the STM32F103RB.；来源 STM32F103RB.pdf，第 10 页；STM32F103RB.pdf，第 1 页

### What is the documented total SRAM capacity for STM32F072RB specifically, rather than a family-wide value?
- **STM32F072RB · What is the documented total SRAM capacity for STM32F072RB specifically, rather than a family-wide value?** 16 Kbytes of total embedded SRAM for the STM32F072RB.；来源 STM32F072RB.pdf，第 13 页；STM32F072RB.pdf，第 1 页

### What is the documented total SRAM capacity for STM32L476RG specifically, rather than a family-wide value?
- **STM32L476RG · What is the documented total SRAM capacity for STM32L476RG specifically, rather than a family-wide value?** 128 KB total SRAM for STM32L476RG.；来源 STM32L476RG.pdf，第 15 页；STM32L476RG.pdf，第 2 页

### What is the documented total SRAM capacity for STM32C5A3ZG specifically, rather than a family-wide value?
- **STM32C5A3ZG · What is the documented total SRAM capacity for STM32C5A3ZG specifically, rather than a family-wide value?** STM32C5A3ZG: 256 Kbytes total SRAM.；来源 STM32C5A3ZG.pdf，第 4 页

### What is the size of the documented ECC-protected segment within the STM32C5A3ZG SRAM total? Report it separately as part of the total, not as additional SRAM.
- **STM32C5A3ZG · What is the size of the documented ECC-protected segment within the STM32C5A3ZG SRAM total? Report it separately as part of the total, not as additional SRAM.** STM32C5A3ZG: 128 Kbytes of SRAM2 with optional ECC, included in the 256-Kbyte SRAM total.；来源 STM32C5A3ZG.pdf，第 4 页；STM32C5A3ZG.pdf，第 9 页

### 修改后

## 逐项结果

### What is the documented total SRAM capacity for STM32F103RB specifically, rather than a family-wide value?
- **STM32F103RB · What is the documented total SRAM capacity for STM32F103RB specifically, rather than a family-wide value?** 20 Kbytes of total SRAM on the STM32F103RB.；厂家未注明；来源 STM32F103RB.pdf，第 10 页；STM32F103RB.pdf，第 1 页

### What is the documented total SRAM capacity for STM32F072RB specifically, rather than a family-wide value?
- **STM32F072RB · What is the documented total SRAM capacity for STM32F072RB specifically, rather than a family-wide value?** 16 Kbytes of total embedded SRAM for the STM32F072RB.；厂家未注明；来源 STM32F072RB.pdf，第 13 页；STM32F072RB.pdf，第 1 页

### What is the documented total SRAM capacity for STM32L476RG specifically, rather than a family-wide value?
- **STM32L476RG · What is the documented total SRAM capacity for STM32L476RG specifically, rather than a family-wide value?** 128 KB total SRAM for STM32L476RG.；厂家未注明；来源 STM32L476RG.pdf，第 15 页；STM32L476RG.pdf，第 2 页

### What is the documented total SRAM capacity for STM32C5A3ZG specifically, rather than a family-wide value?
- **STM32C5A3ZG · What is the documented total SRAM capacity for STM32C5A3ZG specifically, rather than a family-wide value?** STM32C5A3ZG: 256 Kbytes total SRAM.；厂家未注明；来源 STM32C5A3ZG.pdf，第 4 页

### What is the size of the documented ECC-protected segment within the STM32C5A3ZG SRAM total? Report it separately as part of the total, not as additional SRAM.
- **STM32C5A3ZG · What is the size of the documented ECC-protected segment within the STM32C5A3ZG SRAM total? Report it separately as part of the total, not as additional SRAM.** STM32C5A3ZG: 128 Kbytes of SRAM2 with optional ECC, included in the 256-Kbyte SRAM total.；厂家未注明；来源 STM32C5A3ZG.pdf，第 4 页；STM32C5A3ZG.pdf，第 9 页

## M08

### 修改前

### Classify the target product as an ADC, a DAC, or a standalone EEPROM based on its primary function.
- **MCP3421 · Classify the target product as an ADC, a DAC, or a standalone EEPROM based on its primary function.** The MCP3421 is an ADC (single-channel delta-sigma analog-to-digital converter).；来源 MCP3421.pdf，第 1 页
- **MCP4725 · Classify the target product as an ADC, a DAC, or a standalone EEPROM based on its primary function.** MCP4725 is a digital-to-analog converter (DAC) with integrated EEPROM.；来源 MCP4725.pdf，第 1 页
- **24LC256 · Classify the target product as an ADC, a DAC, or a standalone EEPROM based on its primary function.** 24LC256 is a standalone I²C serial EEPROM.；来源 24LC256.pdf，第 45 页

### What is the conversion resolution in bits? Include the mode for each resolution if selectable.
- **MCP3421 · What is the conversion resolution in bits? Include the mode for each resolution if selectable.** Selectable conversion resolution: 12 bits at 240 samples/s (default); 14 bits at 60 samples/s; 16 bits at 15 samples/s; 18 bits at 3.75 samples/s.；来源 MCP3421.pdf，第 16 页
- **MCP4725 · What is the conversion resolution in bits? Include the mode for each resolution if selectable.** DAC conversion resolution: 12 bits (fixed).；来源 MCP4725.pdf，第 1 页；MCP4725.pdf，第 19 页

### What is the standalone EEPROM storage capacity? Retain the stated capacity unit and distinguish bits from bytes.
- **24LC256 · What is the standalone EEPROM storage capacity? Retain the stated capacity unit and distinguish bits from bytes.** 256 Kbit (kilobits, not kilobytes).；来源 24LC256.pdf，第 45 页

### 尚未核实或不适用
- **MCP3421 · What is the standalone EEPROM storage capacity? Retain the stated capacity unit and distinguish bits from bytes.** 不适用；The MCP3421 is an ADC, not a standalone EEPROM, so standalone EEPROM storage capacity does not apply.；来源 MCP3421.pdf，第 1 页
- **MCP4725 · What is the standalone EEPROM storage capacity? Retain the stated capacity unit and distinguish bits from bytes.** 不适用；The MCP4725 is a DAC with integrated EEPROM, not a standalone EEPROM.；来源 MCP4725.pdf，第 1 页
- **24LC256 · What is the conversion resolution in bits? Include the mode for each resolution if selectable.** 不适用；The 24LC256 is a standalone I²C serial EEPROM, not an ADC or a DAC, so conversion resolution does not apply.；来源 24LC256.pdf，第 45 页

### 修改后

## 不可直接比较

### Classify the target product as an ADC, a DAC, or a standalone EEPROM based on its primary function.
工况、单位、数值属性或可比条件未统一，分别列示：
- **MCP3421 · Classify the target product as an ADC, a DAC, or a standalone EEPROM based on its primary function.** The MCP3421 is an ADC (single-channel delta-sigma analog-to-digital converter).；厂家未注明；来源 MCP3421.pdf，第 1 页
- **MCP4725 · Classify the target product as an ADC, a DAC, or a standalone EEPROM based on its primary function.** MCP4725 is a digital-to-analog converter (DAC) with integrated EEPROM.；厂家未注明；来源 MCP4725.pdf，第 1 页
- **24LC256 · Classify the target product as an ADC, a DAC, or a standalone EEPROM based on its primary function.** 24LC256 is a standalone I²C serial EEPROM.；厂家未注明；来源 24LC256.pdf，第 45 页

### What is the conversion resolution in bits? Include the mode for each resolution if selectable.
工况、单位、数值属性或可比条件未统一，分别列示：
- **MCP3421 · What is the conversion resolution in bits? Include the mode for each resolution if selectable.** Selectable conversion resolution: 12 bits at 240 samples/s (default); 14 bits at 60 samples/s; 16 bits at 15 samples/s; 18 bits at 3.75 samples/s.；厂家未注明；来源 MCP3421.pdf，第 16 页
- **MCP4725 · What is the conversion resolution in bits? Include the mode for each resolution if selectable.** DAC conversion resolution: 12 bits (fixed).；厂家未注明；来源 MCP4725.pdf，第 1 页；MCP4725.pdf，第 19 页

## 逐项结果

### What is the standalone EEPROM storage capacity? Retain the stated capacity unit and distinguish bits from bytes.
- **24LC256 · What is the standalone EEPROM storage capacity? Retain the stated capacity unit and distinguish bits from bytes.** 256 Kbit (kilobits, not kilobytes).；厂家未注明；来源 24LC256.pdf，第 45 页

## 未完成或不适用
- **MCP3421 · What is the standalone EEPROM storage capacity? Retain the stated capacity unit and distinguish bits from bytes.** 不适用；The MCP3421 is an ADC, not a standalone EEPROM, so standalone EEPROM storage capacity does not apply.；厂家未注明；来源 MCP3421.pdf，第 1 页
- **MCP4725 · What is the standalone EEPROM storage capacity? Retain the stated capacity unit and distinguish bits from bytes.** 不适用；The MCP4725 is a DAC with integrated EEPROM, not a standalone EEPROM.；厂家未注明；来源 MCP4725.pdf，第 1 页
- **24LC256 · What is the conversion resolution in bits? Include the mode for each resolution if selectable.** 不适用；The 24LC256 is a standalone I²C serial EEPROM, not an ADC or a DAC, so conversion resolution does not apply.；厂家未注明；来源 24LC256.pdf，第 45 页

## M09

### 修改前

### What is the maximum input offset voltage at the high-voltage electrical-characteristics table’s room-temperature reference condition? Include the unit and the stated reference condition.
- **OPA188 · What is the maximum input offset voltage at the high-voltage electrical-characteristics table’s room-temperature reference condition? Include the unit and the stated reference condition.** OPA188 input offset voltage (V_OS): ±25 µV maximum.；The exact room-temperature reference condition could not be verified from the available high-voltage table header.；来源 OPA188.pdf，第 5 页
- **OPA2188 · What is the maximum input offset voltage at the high-voltage electrical-characteristics table’s room-temperature reference condition? Include the unit and the stated reference condition.** 25 µV (Max) — OPA2188 input offset voltage (V_OS).；条件 High-voltage operation: V_S = ±4 V to ±18 V (8 V to 36 V total supply).；T_A = 25 °C; R_L = 10 kΩ connected to V_S/2; common-mode input voltage and V_OUT both equal V_S/2.；来源 OPA2188.pdf，第 5 页

### If the same high-voltage table lists a typical input offset voltage at that room-temperature reference condition, report it with its unit and label it as typical, not maximum.
- **OPA188 · If the same high-voltage table lists a typical input offset voltage at that room-temperature reference condition, report it with its unit and label it as typical, not maximum.** OPA188 input offset voltage (V_OS): ±6 µV typical.；The exact room-temperature reference condition could not be verified from the available high-voltage table header.；来源 OPA188.pdf，第 5 页
- **OPA2188 · If the same high-voltage table lists a typical input offset voltage at that room-temperature reference condition, report it with its unit and label it as typical, not maximum.** 6 µV (Typ) — OPA2188 input offset voltage (V_OS).；条件 High-voltage operation: V_S = ±4 V to ±18 V (8 V to 36 V total supply).；T_A = 25 °C; R_L = 10 kΩ connected to V_S/2; common-mode input voltage and V_OUT both equal V_S/2.；来源 OPA2188.pdf，第 5 页

### 修改后

## 不可直接比较

### What is the maximum input offset voltage at the high-voltage electrical-characteristics table’s room-temperature reference condition? Include the unit and the stated reference condition.
工况、单位、数值属性或可比条件未统一，分别列示：
- **OPA188 · What is the maximum input offset voltage at the high-voltage electrical-characteristics table’s room-temperature reference condition? Include the unit and the stated reference condition.** OPA188 input offset voltage (V_OS): ±25 µV maximum.；The exact room-temperature reference condition could not be verified from the available high-voltage table header.；厂家未注明；来源 OPA188.pdf，第 5 页
- **OPA2188 · What is the maximum input offset voltage at the high-voltage electrical-characteristics table’s room-temperature reference condition? Include the unit and the stated reference condition.** 25 µV (Max) — OPA2188 input offset voltage (V_OS).；厂家未注明；条件 High-voltage operation: V_S = ±4 V to ±18 V (8 V to 36 V total supply).；T_A = 25 °C; R_L = 10 kΩ connected to V_S/2; common-mode input voltage and V_OUT both equal V_S/2.；来源 OPA2188.pdf，第 5 页

### If the same high-voltage table lists a typical input offset voltage at that room-temperature reference condition, report it with its unit and label it as typical, not maximum.
工况、单位、数值属性或可比条件未统一，分别列示：
- **OPA188 · If the same high-voltage table lists a typical input offset voltage at that room-temperature reference condition, report it with its unit and label it as typical, not maximum.** OPA188 input offset voltage (V_OS): ±6 µV typical.；The exact room-temperature reference condition could not be verified from the available high-voltage table header.；厂家未注明；来源 OPA188.pdf，第 5 页
- **OPA2188 · If the same high-voltage table lists a typical input offset voltage at that room-temperature reference condition, report it with its unit and label it as typical, not maximum.** 6 µV (Typ) — OPA2188 input offset voltage (V_OS).；厂家未注明；条件 High-voltage operation: V_S = ±4 V to ±18 V (8 V to 36 V total supply).；T_A = 25 °C; R_L = 10 kΩ connected to V_S/2; common-mode input voltage and V_OUT both equal V_S/2.；来源 OPA2188.pdf，第 5 页

## M10

### 修改前

### What bus type or interface standard does SN65HVD230 support?
- **SN65HVD230 · What bus type or interface standard does SN65HVD230 support?** SN65HVD230 is a Controller Area Network (CAN) transceiver compatible with the ISO 11898-2 High-Speed CAN physical-layer standard.；来源 SN65HVD230.pdf，第 1 页

### What is the maximum stated data rate for SN65HVD230, including any stated condition on that rate?
- **SN65HVD230 · What is the maximum stated data rate for SN65HVD230, including any stated condition on that rate?** 1 Mbps maximum design signaling rate for SN65HVD230.；条件 The rate footnote defines signaling rate as voltage transitions per second, expressed in bps; it specifies no operating or test condition.；来源 SN65HVD230.pdf，第 1 页

### What bus type or interface standard does THVD1450 support?
- **THVD1450 · What bus type or interface standard does THVD1450 support?** Half-duplex RS-485.；来源 THVD1450.pdf，第 18 页

### What is the maximum stated data rate for THVD1450, including any stated condition on that rate?
- **THVD1450 · What is the maximum stated data rate for THVD1450, including any stated condition on that rate?** 50 Mbps (maximum signaling rate).；条件 Over the operating free-air temperature range, unless otherwise noted.；The interconnect must be short enough, or have sufficiently low attenuation at signal frequencies, to avoid degrading the data.；来源 THVD1450.pdf，第 9 页；THVD1450.pdf，第 23 页

### What bus type or interface standard does SN75176B support?
- **SN75176B · What bus type or interface standard does SN75176B support?** The SN75176B is a bidirectional, balanced differential multipoint bus transceiver for RS-485 (TIA/EIA-485-A) and RS-422 (TIA/EIA-422-B). It also meets ITU-T V.11 and X.27.；来源 SN75176B.pdf，第 12 页；SN75176B.pdf，第 14 页

### Does bitrate alone establish that SN65HVD230 and THVD1450 are interface substitutes? Explain how their documented bus standards bear on that conclusion.
- **SN65HVD230、THVD1450 · Does bitrate alone establish that SN65HVD230 and THVD1450 are interface substitutes? Explain how their documented bus standards bear on that conclusion.** No. Bitrate alone does not establish interface substitutability. The SN65HVD230 is documented for ISO 11898-2 High-Speed CAN, while the THVD1450 is documented for half-duplex RS-485. Even a matching bitrate would not establish compatibility with the other device’s bus standard.；条件 A direct replacement must support the bus standard required by the application.；来源 SN65HVD230.pdf，第 1 页；THVD1450.pdf，第 18 页

### 修改后

## 逐项结果

### What bus type or interface standard does SN65HVD230 support?
- **SN65HVD230 · What bus type or interface standard does SN65HVD230 support?** SN65HVD230 is a Controller Area Network (CAN) transceiver compatible with the ISO 11898-2 High-Speed CAN physical-layer standard.；厂家未注明；来源 SN65HVD230.pdf，第 1 页

### What is the maximum stated data rate for SN65HVD230, including any stated condition on that rate?
- **SN65HVD230 · What is the maximum stated data rate for SN65HVD230, including any stated condition on that rate?** 1 Mbps maximum design signaling rate for SN65HVD230.；厂家未注明；条件 The rate footnote defines signaling rate as voltage transitions per second, expressed in bps; it specifies no operating or test condition.；来源 SN65HVD230.pdf，第 1 页

### What bus type or interface standard does THVD1450 support?
- **THVD1450 · What bus type or interface standard does THVD1450 support?** Half-duplex RS-485.；厂家未注明；来源 THVD1450.pdf，第 18 页

### What is the maximum stated data rate for THVD1450, including any stated condition on that rate?
- **THVD1450 · What is the maximum stated data rate for THVD1450, including any stated condition on that rate?** 50 Mbps (maximum signaling rate).；厂家未注明；条件 Over the operating free-air temperature range, unless otherwise noted.；The interconnect must be short enough, or have sufficiently low attenuation at signal frequencies, to avoid degrading the data.；来源 THVD1450.pdf，第 9 页；THVD1450.pdf，第 23 页

### What bus type or interface standard does SN75176B support?
- **SN75176B · What bus type or interface standard does SN75176B support?** The SN75176B is a bidirectional, balanced differential multipoint bus transceiver for RS-485 (TIA/EIA-485-A) and RS-422 (TIA/EIA-422-B). It also meets ITU-T V.11 and X.27.；厂家未注明；来源 SN75176B.pdf，第 12 页；SN75176B.pdf，第 14 页

### Does bitrate alone establish that SN65HVD230 and THVD1450 are interface substitutes? Explain how their documented bus standards bear on that conclusion.
- **SN65HVD230、THVD1450 · Does bitrate alone establish that SN65HVD230 and THVD1450 are interface substitutes? Explain how their documented bus standards bear on that conclusion.** No. Bitrate alone does not establish interface substitutability. The SN65HVD230 is documented for ISO 11898-2 High-Speed CAN, while the THVD1450 is documented for half-duplex RS-485. Even a matching bitrate would not establish compatibility with the other device’s bus standard.；厂家未注明；条件 A direct replacement must support the bus standard required by the application.；来源 SN65HVD230.pdf，第 1 页；THVD1450.pdf，第 18 页

## M11

### 修改前

### What is the maximum ADC conversion resolution stated in the manual, in bits?
- **ADS1115 · What is the maximum ADC conversion resolution stated in the manual, in bits?** 16 bits (ADS1115 maximum ADC conversion resolution).；来源 ADS1115.pdf，第 3 页
- **MCP3421 · What is the maximum ADC conversion resolution stated in the manual, in bits?** MCP3421: 18 bits (maximum ADC conversion resolution).；来源 MCP3421.pdf，第 1 页

### What is the fastest listed sampling or conversion rate at the maximum stated resolution? Give the rate and its unit, and do not substitute a rate listed for reduced resolution.
- **ADS1115 · What is the fastest listed sampling or conversion rate at the maximum stated resolution? Give the rate and its unit, and do not substitute a rate listed for reduced resolution.** 860 samples per second (SPS) maximum at 16-bit resolution for the ADS1115.；来源 ADS1115.pdf，第 3 页
- **MCP3421 · What is the fastest listed sampling or conversion rate at the maximum stated resolution? Give the rate and its unit, and do not substitute a rate listed for reduced resolution.** MCP3421: 5.1 samples per second (SPS), Max, at 18-bit resolution.；条件 18-bit mode (S1,S0 = 11).；T_A = −40°C to +85°C; V_DD = +5.0 V; V_SS = 0 V; V_IN+ = V_IN− = V_REF/2.；来源 MCP3421.pdf，第 3 页

### 修改后

## 不可直接比较

### What is the maximum ADC conversion resolution stated in the manual, in bits?
工况、单位、数值属性或可比条件未统一，分别列示：
- **ADS1115 · What is the maximum ADC conversion resolution stated in the manual, in bits?** 16 bits (ADS1115 maximum ADC conversion resolution).；厂家未注明；来源 ADS1115.pdf，第 3 页
- **MCP3421 · What is the maximum ADC conversion resolution stated in the manual, in bits?** MCP3421: 18 bits (maximum ADC conversion resolution).；厂家未注明；来源 MCP3421.pdf，第 1 页

### What is the fastest listed sampling or conversion rate at the maximum stated resolution? Give the rate and its unit, and do not substitute a rate listed for reduced resolution.
工况、单位、数值属性或可比条件未统一，分别列示：
- **ADS1115 · What is the fastest listed sampling or conversion rate at the maximum stated resolution? Give the rate and its unit, and do not substitute a rate listed for reduced resolution.** 860 samples per second (SPS) maximum at 16-bit resolution for the ADS1115.；厂家未注明；来源 ADS1115.pdf，第 3 页
- **MCP3421 · What is the fastest listed sampling or conversion rate at the maximum stated resolution? Give the rate and its unit, and do not substitute a rate listed for reduced resolution.** MCP3421: 5.1 samples per second (SPS), Max, at 18-bit resolution.；厂家未注明；条件 18-bit mode (S1,S0 = 11).；T_A = −40°C to +85°C; V_DD = +5.0 V; V_SS = 0 V; V_IN+ = V_IN− = V_REF/2.；来源 MCP3421.pdf，第 3 页

## M12

### 修改前

### What is the minimum rated operating supply voltage for TMP117, including any documented conditions that qualify this endpoint?
- **TMP117 · What is the minimum rated operating supply voltage for TMP117, including any documented conditions that qualify this endpoint?** TMP117 V+ (Min): 1.7 V or 1.8 V, depending on the ambient temperature range.；条件 1.7 V applies for T_A = −55 °C to +70 °C.；1.8 V applies for the full T_A range of −55 °C to +150 °C.；来源 TMP117.pdf，第 5 页

### What is the maximum rated operating supply voltage for TMP117, including any documented conditions that qualify this endpoint?
- **TMP117 · What is the maximum rated operating supply voltage for TMP117, including any documented conditions that qualify this endpoint?** TMP117 V+ (Max): 5.5 V.；条件 T_A = −55 °C to +150 °C; the same maximum applies over the narrower −55 °C to +70 °C range.；来源 TMP117.pdf，第 5 页

### What is the minimum rated operating supply voltage for 24LC256, including any documented conditions that qualify this endpoint?
- **24LC256 · What is the minimum rated operating supply voltage for 24LC256, including any documented conditions that qualify this endpoint?** 2.5 V (Min), rated operating supply voltage (VCC) for 24LC256.；条件 Industrial (I): TA = −40 °C to +85 °C; Extended (E): TA = −40 °C to +125 °C.；来源 24LC256.pdf，第 1 页；24LC256.pdf，第 3 页

### What is the maximum rated operating supply voltage for 24LC256, including any documented conditions that qualify this endpoint?
- **24LC256 · What is the maximum rated operating supply voltage for 24LC256, including any documented conditions that qualify this endpoint?** 5.5 V (Max), rated operating supply voltage (VCC) for 24LC256.；条件 Industrial (I): TA = −40 °C to +85 °C; Extended (E): TA = −40 °C to +125 °C.；来源 24LC256.pdf，第 1 页；24LC256.pdf，第 3 页

### Which parts pass or fail the regulated 2.0 V supply condition based on whether 2.0 V lies within their documented operating supply ranges? Preserve any applicable range qualifications.
- **TMP117、24LC256 · Which parts pass or fail the regulated 2.0 V supply condition based on whether 2.0 V lies within their documented operating supply ranges? Preserve any applicable range qualifications.** TMP117 passes: 2.0 V is within both documented operating supply ranges. 24LC256 fails: 2.0 V is below the 2.5 V operating minimum for both temperature grades.；条件 TMP117: 1.7–5.5 V for −55 °C to +70 °C; 1.8–5.5 V for the full −55 °C to +150 °C range.；24LC256: Industrial (I), −40 °C to +85 °C; Extended (E), −40 °C to +125 °C.；1.7 V applies for T_A = −55 °C to +70 °C.；1.8 V applies for the full T_A range of −55 °C to +150 °C.；T_A = −55 °C to +150 °C; the same maximum applies over the narrower −55 °C to +70 °C range.；Industrial (I): TA = −40 °C to +85 °C; Extended (E): TA = −40 °C to +125 °C.；来源 TMP117.pdf，第 5 页；24LC256.pdf，第 1 页；24LC256.pdf，第 3 页

### 修改后

## 逐项结果

### What is the minimum rated operating supply voltage for TMP117, including any documented conditions that qualify this endpoint?
- **TMP117 · What is the minimum rated operating supply voltage for TMP117, including any documented conditions that qualify this endpoint?** TMP117 V+ (Min): 1.7 V or 1.8 V, depending on the ambient temperature range.；厂家未注明；条件 1.7 V applies for T_A = −55 °C to +70 °C.；1.8 V applies for the full T_A range of −55 °C to +150 °C.；来源 TMP117.pdf，第 5 页

### What is the maximum rated operating supply voltage for TMP117, including any documented conditions that qualify this endpoint?
- **TMP117 · What is the maximum rated operating supply voltage for TMP117, including any documented conditions that qualify this endpoint?** TMP117 V+ (Max): 5.5 V.；厂家未注明；条件 T_A = −55 °C to +150 °C; the same maximum applies over the narrower −55 °C to +70 °C range.；来源 TMP117.pdf，第 5 页

### What is the minimum rated operating supply voltage for 24LC256, including any documented conditions that qualify this endpoint?
- **24LC256 · What is the minimum rated operating supply voltage for 24LC256, including any documented conditions that qualify this endpoint?** 2.5 V (Min), rated operating supply voltage (VCC) for 24LC256.；厂家未注明；条件 Industrial (I): TA = −40 °C to +85 °C; Extended (E): TA = −40 °C to +125 °C.；来源 24LC256.pdf，第 1 页；24LC256.pdf，第 3 页

### What is the maximum rated operating supply voltage for 24LC256, including any documented conditions that qualify this endpoint?
- **24LC256 · What is the maximum rated operating supply voltage for 24LC256, including any documented conditions that qualify this endpoint?** 5.5 V (Max), rated operating supply voltage (VCC) for 24LC256.；厂家未注明；条件 Industrial (I): TA = −40 °C to +85 °C; Extended (E): TA = −40 °C to +125 °C.；来源 24LC256.pdf，第 1 页；24LC256.pdf，第 3 页

### Which parts pass or fail the regulated 2.0 V supply condition based on whether 2.0 V lies within their documented operating supply ranges? Preserve any applicable range qualifications.
- **TMP117、24LC256 · Which parts pass or fail the regulated 2.0 V supply condition based on whether 2.0 V lies within their documented operating supply ranges? Preserve any applicable range qualifications.** TMP117 passes: 2.0 V is within both documented operating supply ranges. 24LC256 fails: 2.0 V is below the 2.5 V operating minimum for both temperature grades.；厂家未注明；条件 TMP117: 1.7–5.5 V for −55 °C to +70 °C; 1.8–5.5 V for the full −55 °C to +150 °C range.；24LC256: Industrial (I), −40 °C to +85 °C; Extended (E), −40 °C to +125 °C.；1.7 V applies for T_A = −55 °C to +70 °C.；1.8 V applies for the full T_A range of −55 °C to +150 °C.；T_A = −55 °C to +150 °C; the same maximum applies over the narrower −55 °C to +70 °C range.；Industrial (I): TA = −40 °C to +85 °C; Extended (E): TA = −40 °C to +125 °C.；来源 TMP117.pdf，第 5 页；24LC256.pdf，第 1 页；24LC256.pdf，第 3 页

## q017

### 修改前

### 电平转换
- **PCA9617ADP · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** 是。PCA9617ADP 是用于 Fast-mode Plus I²C 或 SMBus 的双向电平转换器，可对数据线（SDA）和时钟线（SCL）进行双向缓冲和电平转换；条件 两侧电压范围分别为 0.8–5.5 V 和 2.2–5.5 V。；来源 SPT2020061315946.pdf，第 1 页；SPT2020061315946.pdf，第 3 页
- **TCA9617BDGKR · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** TCA9617BDGKR 是 I²C/SMBus 双向缓冲器，支持升电平和降电平转换；是，属于信号电平转换器件；来源 SPEC2026040200126.pdf，第 1 页；SPEC2026040200126.pdf，第 20 页
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** PI6ULS5V9617AUEX：是，属于双向信号电平转换器件，支持 I²C 或 SMBus 的升、降电平转换；PCN-PI6ULS5V9617AUEX：现有手册证据无法确认其为独立型号或与 PI6ULS5V9617AUEX 等同，因此无法确认该型号的分类；来源 SPT20200613738405.pdf，第 7 页；SPT20200613738405.pdf，第 13 页
- **NCA9617A-DMSR · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** 是。NCA9617A-DMSR 是用于 I²C 总线和 SMBus 的双通道双向缓冲器，支持升压和降压电平转换；来源 Spec2025060400103.pdf，第 1 页；Spec2025060400103.pdf，第 14 页
- **TPT29617X-VS1R-S · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** 是。TPT29617X-VS1R-S 是用于 I²C SDA/SCL 信号线的双通道双向电平转换器兼中继器，兼容 SMBus，支持升压和降压电平转换；来源 Spec2025092900237.pdf，第 11 页；Spec2025092900237.pdf，第 20 页

### 信号引脚
- **PCA9617ADP · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** PCA9617ADP，TSSOP8（亦称 MSOP8，SOT505-1）：A 端双向输入 SCLA（2 脚）、SDAA（3 脚）；B 端双向输入 SCLB（7 脚）、SDAB（6 脚）；使能输入 EN（5 脚）；来源 SPT2020061315946.pdf，第 3 页；SPT2020061315946.pdf，第 5 页；SPT2020061315946.pdf，第 1 页；SPT2020061315946.pdf，第 2 页
- **PCA9617ADP · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** PCA9617ADP，TSSOP8（亦称 MSOP8，SOT505-1）：A 端双向输出 SCLA（2 脚）、SDAA（3 脚）；B 端双向输出 SCLB（7 脚）、SDAB（6 脚）；来源 SPT2020061315946.pdf，第 3 页；SPT2020061315946.pdf，第 5 页；SPT2020061315946.pdf，第 1 页
- **TCA9617BDGKR · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** TCA9617BDGKR：DGK（8 引脚 VSSOP）。双向信号输入：SCLA（2）、SDAA（3）、SDAB（6）、SCLB（7）；另有高有效使能输入 EN（5）；来源 SPEC2026040200126.pdf，第 20 页；SPEC2026040200126.pdf，第 3 页；SPEC2026040200126.pdf，第 1 页
- **TCA9617BDGKR · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** TCA9617BDGKR：DGK（8 引脚 VSSOP）。可作为信号输出的双向引脚：SCLA（2）、SDAA（3）、SDAB（6）、SCLB（7）；来源 SPEC2026040200126.pdf，第 20 页；SPEC2026040200126.pdf，第 3 页；SPEC2026040200126.pdf，第 1 页
- **NCA9617A-DMSR · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** NCA9617A-DMSR（MSOP-8）：双向信号输入为 SCLA（2 脚）、SDAA（3 脚）、SDAB（6 脚）、SCLB（7 脚）；另有使能输入 EN（5 脚），不传输总线信号；来源 Spec2025060400103.pdf，第 14 页；Spec2025060400103.pdf，第 3 页；Spec2025060400103.pdf，第 9 页
- **NCA9617A-DMSR · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** NCA9617A-DMSR（MSOP-8）：双向信号输出为 SCLA（2 脚）、SDAA（3 脚）、SDAB（6 脚）、SCLB（7 脚）；来源 Spec2025060400103.pdf，第 14 页；Spec2025060400103.pdf，第 3 页；Spec2025060400103.pdf，第 9 页
- **TPT29617X-VS1R-S · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** TPT29617X-VS1R-S（MSOP8）：双向信号输入为 SCL1（2 脚）、SDA1（3 脚）、SCL2（7 脚）、SDA2（6 脚）；EN（5 脚）是独立的使能控制输入，不是总线信号端口；来源 Spec2025092900237.pdf，第 20 页；Spec2025092900237.pdf，第 4 页；Spec2025092900237.pdf，第 1 页；Spec2025092900237.pdf，第 12 页
- **TPT29617X-VS1R-S · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** TPT29617X-VS1R-S（MSOP8）：可作信号输出的双向引脚为 SCL1（2 脚）、SDA1（3 脚）、SCL2（7 脚）、SDA2（6 脚）；来源 Spec2025092900237.pdf，第 20 页；Spec2025092900237.pdf，第 4 页；Spec2025092900237.pdf，第 1 页

### VOH
- **PCA9617ADP · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** A 端 SCLA、SDAA 与 B 端 SCLB、SDAB 均为开漏输出，不主动驱动高电平；两侧总线的逻辑高电平由各自的外部上拉提供；不适用主动驱动的 VOH。查证截止前未核对完整静态特性表，不能另行断言表中未列 VOH；来源 SPT2020061315946.pdf，第 6 页；SPT2020061315946.pdf，第 5 页
- **NCA9617A-DMSR · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** A 侧（SCLA、SDAA）和 B 侧（SCLB、SDAB）均不主动驱动高电平；下拉驱动释放后，由各侧外部上拉电阻建立高电平，因此没有器件主动驱动的 VOH 数值可报；这是输出级的工作方式，不是仅凭未检得 VOH 表项作出的判断；条件 A、B 两侧总线均须配置外部上拉。；来源 Spec2025060400103.pdf，第 9 页

### 开漏输出
- **PCA9617ADP · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 是。A 端 SCLA（2 脚）、SDAA（3 脚）和 B 端 SCLB（7 脚）、SDAB（6 脚）的输出级本身为开漏，主动下拉而不主动驱动高电平，并非仅兼容外部开漏总线；来源 SPT2020061315946.pdf，第 6 页；SPT2020061315946.pdf，第 1 页；SPT2020061315946.pdf，第 5 页
- **TCA9617BDGKR · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 是。SCLA（2）、SDAA（3）、SDAB（6）、SCLB（7）的输出级本身为开漏：内部驱动器下拉，释放后由外部上拉电阻拉高，并非仅兼容外部开漏总线；条件 A、B 两侧总线均需外部上拉。；来源 SPEC2026040200126.pdf，第 1 页；SPEC2026040200126.pdf，第 10 页；SPEC2026040200126.pdf，第 3 页
- **NCA9617A-DMSR · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 是。SCLA、SDAA、SCLB、SDAB 的输出级本身为开漏：主动下拉，释放后由外部电阻上拉，不只是兼容外部开漏总线；条件 A、B 两侧总线均须配置外部上拉。；来源 Spec2025060400103.pdf，第 1 页；Spec2025060400103.pdf，第 9 页

### 方向控制
- **PCA9617ADP · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 否。手册描述的是按总线电压状态自动双向传递：SCLA（2 脚）与 SCLB（7 脚）、SDAA（3 脚）与 SDAB（6 脚）之间，缓冲器检测输入低电平并向对侧传递；B 端自身下拉形成的低电平不会被其输入识别为低电平；手册所述机制是电压门限检测，不是按外部输入驱动电流判向，也不依赖外部方向控制；条件 器件已上电且 EN 为高。；来源 SPT2020061315946.pdf，第 6 页；SPT2020061315946.pdf，第 1 页；SPT2020061315946.pdf，第 5 页
- **PCA9617ADP · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 否。PCA9617ADP 无 DIR 或等效方向选择引脚。EN（5 脚）为高电平有效的缓冲器使能输入，不用于选择转换方向；来源 SPT2020061315946.pdf，第 5 页；SPT2020061315946.pdf，第 2 页；SPT2020061315946.pdf，第 6 页
- **TCA9617BDGKR · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 否。SCLA（2）↔ SCLB（7）、SDAA（3）↔ SDAB（6）按总线输入电压状态自动传递：A 侧降至 0.3 × VCCA 以下时开启对应的 B 侧下拉；B 侧先降至 VLB 以下时开启对应的 A 侧下拉；手册所述机制是检测电压门限，不是靠外部输入驱动电流判向，也不需外部方向控制；条件 已上电且 EN（5）为高电平。；来源 SPEC2026040200126.pdf，第 10 页；SPEC2026040200126.pdf，第 3 页
- **TCA9617BDGKR · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 否。无 DIR 或等效方向控制引脚。EN（5）是高有效中继器使能输入，不选择转换方向；来源 SPEC2026040200126.pdf，第 3 页；SPEC2026040200126.pdf，第 10 页
- **NCA9617A-DMSR · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 否。手册所述机制是按端口电压状态自动传递低电平，不以外部输入驱动电流判向，也无需外部选择方向。A 侧（SCLA、SDAA）低于 0.3×VCCA 时，开启对应 B 侧（SCLB、SDAB）的下拉；B 侧先下降且低于 0.4 V 时，开启对应 A 侧的下拉；条件 器件已完成上电且 EN 为高。；来源 Spec2025060400103.pdf，第 9 页
- **NCA9617A-DMSR · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 否。不需要外部驱动 DIR 或等效方向控制引脚。EN（5 脚）是高电平有效的使能输入，控制缓冲器开启或隔离，不选择 A→B 或 B→A；来源 Spec2025060400103.pdf，第 3 页；Spec2025060400103.pdf，第 9 页

### 尚未核实或不适用
- **PCA9617ADP · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 查证失败；查证截止前未核对完整静态特性表，无法确认各端口及 EN 的 VIL 限值和适用工况
- **PCA9617ADP · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 查证失败；查证截止前未核对完整静态特性表，现有 VIH 表行未保留端口分组，无法确认各端口及 EN 的限值和适用工况
- **PCA9617ADP · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 查证失败；查证截止前未核对完整静态特性表，无法确认 A、B 两端 VOL 的规格限值及其供电、负载电流和测试条件；典型曲线不能替代规格限值
- **TCA9617BDGKR · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 查证失败；查证截止前未完成 A、B 两侧总线输入 VIL 表项及其适用条件的核对；条件 EN：VCCB = 2.2–5.5 V。；来源 SPEC2026040200126.pdf，第 5 页；SPEC2026040200126.pdf，第 3 页
- **TCA9617BDGKR · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 查证失败；查证截止前未完成 A 侧、B 侧及 EN 的 VIH 规格及适用条件的核对
- **TCA9617BDGKR · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** 查证失败；查证截止前未完成电气规格表核对，不能确认手册是否另列 VOH 规格；来源 SPEC2026040200126.pdf，第 10 页
- **TCA9617BDGKR · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 查证失败；查证截止前未核对到 A、B 两侧 VOL 的电气规格表项，无法确认 Min/Typ/Max 及对应的供电、负载电流和测试条件
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证
- **NCA9617A-DMSR · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 查证失败；截止前未核对完整电气特性表的端口分组及适用供电和测试条件，无法逐端口确认 VIL
- **NCA9617A-DMSR · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 查证失败；截止前未核对完整电气特性表，无法逐端口确认 VIH 及适用供电和测试条件
- **NCA9617A-DMSR · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 查证失败；截止前仅取得部分 VOL 表格行，未核对完整端口分组及全部供电、负载电流和测试条件，无法逐端口完整确认
- **TPT29617X-VS1R-S · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论
- **TPT29617X-VS1R-S · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论
- **TPT29617X-VS1R-S · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论
- **TPT29617X-VS1R-S · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论
- **TPT29617X-VS1R-S · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论
- **TPT29617X-VS1R-S · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论
- **TPT29617X-VS1R-S · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** 待确认；TPT29617A-VS1R：是，属于双通道双向 I²C 总线电平转换器，兼具中继功能；TPT29617A-VS1R-S：现有手册证据无法确认该订购型号是否适用上述功能描述；来源 Spec2026041700167.pdf，第 10 页；Spec2026041700167.pdf，第 19 页
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** 待确认；前置查证未确认，本字段待确认
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** 待确认；前置查证未确认，本字段待确认
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 待确认；前置查证未确认，本字段待确认
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 待确认；前置查证未确认，本字段待确认
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** 待确认；前置查证未确认，本字段待确认
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 待确认；前置查证未确认，本字段待确认
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 待确认；前置查证未确认，本字段待确认
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 待确认；前置查证未确认，本字段待确认
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 待确认；前置查证未确认，本字段待确认

### 覆盖及执行提示
- 缺少就绪原题手册：doc-c5bdf4f96020a08b4e4ac45603572c95: not ingested

### 修改后

## 不可直接比较

### 电平转换
工况、单位、数值属性或可比条件未统一，分别列示：
- **PCA9617ADP · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** 是。PCA9617ADP 是用于 Fast-mode Plus I²C 或 SMBus 的双向电平转换器，可对数据线（SDA）和时钟线（SCL）进行双向缓冲和电平转换；厂家未注明；条件 两侧电压范围分别为 0.8–5.5 V 和 2.2–5.5 V。；来源 SPT2020061315946.pdf，第 1 页；SPT2020061315946.pdf，第 3 页
- **TCA9617BDGKR · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** TCA9617BDGKR 是 I²C/SMBus 双向缓冲器，支持升电平和降电平转换；是，属于信号电平转换器件；厂家未注明；来源 SPEC2026040200126.pdf，第 1 页；SPEC2026040200126.pdf，第 20 页
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** PI6ULS5V9617AUEX：是，属于双向信号电平转换器件，支持 I²C 或 SMBus 的升、降电平转换；PCN-PI6ULS5V9617AUEX：现有手册证据无法确认其为独立型号或与 PI6ULS5V9617AUEX 等同，因此无法确认该型号的分类；厂家未注明；来源 SPT20200613738405.pdf，第 7 页；SPT20200613738405.pdf，第 13 页
- **NCA9617A-DMSR · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** 是。NCA9617A-DMSR 是用于 I²C 总线和 SMBus 的双通道双向缓冲器，支持升压和降压电平转换；厂家未注明；来源 Spec2025060400103.pdf，第 1 页；Spec2025060400103.pdf，第 14 页
- **TPT29617X-VS1R-S · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** 是。TPT29617X-VS1R-S 是用于 I²C SDA/SCL 信号线的双通道双向电平转换器兼中继器，兼容 SMBus，支持升压和降压电平转换；厂家未注明；来源 Spec2025092900237.pdf，第 11 页；Spec2025092900237.pdf，第 20 页

### 信号引脚
工况、单位、数值属性或可比条件未统一，分别列示：
- **PCA9617ADP · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** PCA9617ADP，TSSOP8（亦称 MSOP8，SOT505-1）：A 端双向输入 SCLA（2 脚）、SDAA（3 脚）；B 端双向输入 SCLB（7 脚）、SDAB（6 脚）；使能输入 EN（5 脚）；厂家未注明；来源 SPT2020061315946.pdf，第 3 页；SPT2020061315946.pdf，第 5 页；SPT2020061315946.pdf，第 1 页；SPT2020061315946.pdf，第 2 页
- **TCA9617BDGKR · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** TCA9617BDGKR：DGK（8 引脚 VSSOP）。双向信号输入：SCLA（2）、SDAA（3）、SDAB（6）、SCLB（7）；另有高有效使能输入 EN（5）；厂家未注明；来源 SPEC2026040200126.pdf，第 20 页；SPEC2026040200126.pdf，第 3 页；SPEC2026040200126.pdf，第 1 页
- **NCA9617A-DMSR · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** NCA9617A-DMSR（MSOP-8）：双向信号输入为 SCLA（2 脚）、SDAA（3 脚）、SDAB（6 脚）、SCLB（7 脚）；另有使能输入 EN（5 脚），不传输总线信号；厂家未注明；来源 Spec2025060400103.pdf，第 14 页；Spec2025060400103.pdf，第 3 页；Spec2025060400103.pdf，第 9 页
- **TPT29617X-VS1R-S · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** TPT29617X-VS1R-S（MSOP8）：双向信号输入为 SCL1（2 脚）、SDA1（3 脚）、SCL2（7 脚）、SDA2（6 脚）；EN（5 脚）是独立的使能控制输入，不是总线信号端口；厂家未注明；来源 Spec2025092900237.pdf，第 20 页；Spec2025092900237.pdf，第 4 页；Spec2025092900237.pdf，第 1 页；Spec2025092900237.pdf，第 12 页

### 信号引脚
工况、单位、数值属性或可比条件未统一，分别列示：
- **PCA9617ADP · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** PCA9617ADP，TSSOP8（亦称 MSOP8，SOT505-1）：A 端双向输出 SCLA（2 脚）、SDAA（3 脚）；B 端双向输出 SCLB（7 脚）、SDAB（6 脚）；厂家未注明；来源 SPT2020061315946.pdf，第 3 页；SPT2020061315946.pdf，第 5 页；SPT2020061315946.pdf，第 1 页
- **TCA9617BDGKR · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** TCA9617BDGKR：DGK（8 引脚 VSSOP）。可作为信号输出的双向引脚：SCLA（2）、SDAA（3）、SDAB（6）、SCLB（7）；厂家未注明；来源 SPEC2026040200126.pdf，第 20 页；SPEC2026040200126.pdf，第 3 页；SPEC2026040200126.pdf，第 1 页
- **NCA9617A-DMSR · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** NCA9617A-DMSR（MSOP-8）：双向信号输出为 SCLA（2 脚）、SDAA（3 脚）、SDAB（6 脚）、SCLB（7 脚）；厂家未注明；来源 Spec2025060400103.pdf，第 14 页；Spec2025060400103.pdf，第 3 页；Spec2025060400103.pdf，第 9 页
- **TPT29617X-VS1R-S · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** TPT29617X-VS1R-S（MSOP8）：可作信号输出的双向引脚为 SCL1（2 脚）、SDA1（3 脚）、SCL2（7 脚）、SDA2（6 脚）；厂家未注明；来源 Spec2025092900237.pdf，第 20 页；Spec2025092900237.pdf，第 4 页；Spec2025092900237.pdf，第 1 页

### VOH
工况、单位、数值属性或可比条件未统一，分别列示：
- **PCA9617ADP · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** A 端 SCLA、SDAA 与 B 端 SCLB、SDAB 均为开漏输出，不主动驱动高电平；两侧总线的逻辑高电平由各自的外部上拉提供；不适用主动驱动的 VOH。查证截止前未核对完整静态特性表，不能另行断言表中未列 VOH；厂家未注明；来源 SPT2020061315946.pdf，第 6 页；SPT2020061315946.pdf，第 5 页
- **NCA9617A-DMSR · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** A 侧（SCLA、SDAA）和 B 侧（SCLB、SDAB）均不主动驱动高电平；下拉驱动释放后，由各侧外部上拉电阻建立高电平，因此没有器件主动驱动的 VOH 数值可报；这是输出级的工作方式，不是仅凭未检得 VOH 表项作出的判断；厂家未注明；条件 A、B 两侧总线均须配置外部上拉。；来源 Spec2025060400103.pdf，第 9 页

### 开漏输出
工况、单位、数值属性或可比条件未统一，分别列示：
- **PCA9617ADP · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 是。A 端 SCLA（2 脚）、SDAA（3 脚）和 B 端 SCLB（7 脚）、SDAB（6 脚）的输出级本身为开漏，主动下拉而不主动驱动高电平，并非仅兼容外部开漏总线；厂家未注明；来源 SPT2020061315946.pdf，第 6 页；SPT2020061315946.pdf，第 1 页；SPT2020061315946.pdf，第 5 页
- **TCA9617BDGKR · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 是。SCLA（2）、SDAA（3）、SDAB（6）、SCLB（7）的输出级本身为开漏：内部驱动器下拉，释放后由外部上拉电阻拉高，并非仅兼容外部开漏总线；厂家未注明；条件 A、B 两侧总线均需外部上拉。；来源 SPEC2026040200126.pdf，第 1 页；SPEC2026040200126.pdf，第 10 页；SPEC2026040200126.pdf，第 3 页
- **NCA9617A-DMSR · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 是。SCLA、SDAA、SCLB、SDAB 的输出级本身为开漏：主动下拉，释放后由外部电阻上拉，不只是兼容外部开漏总线；厂家未注明；条件 A、B 两侧总线均须配置外部上拉。；来源 Spec2025060400103.pdf，第 1 页；Spec2025060400103.pdf，第 9 页

### 方向控制
工况、单位、数值属性或可比条件未统一，分别列示：
- **PCA9617ADP · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 否。手册描述的是按总线电压状态自动双向传递：SCLA（2 脚）与 SCLB（7 脚）、SDAA（3 脚）与 SDAB（6 脚）之间，缓冲器检测输入低电平并向对侧传递；B 端自身下拉形成的低电平不会被其输入识别为低电平；手册所述机制是电压门限检测，不是按外部输入驱动电流判向，也不依赖外部方向控制；厂家未注明；条件 器件已上电且 EN 为高。；来源 SPT2020061315946.pdf，第 6 页；SPT2020061315946.pdf，第 1 页；SPT2020061315946.pdf，第 5 页
- **TCA9617BDGKR · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 否。SCLA（2）↔ SCLB（7）、SDAA（3）↔ SDAB（6）按总线输入电压状态自动传递：A 侧降至 0.3 × VCCA 以下时开启对应的 B 侧下拉；B 侧先降至 VLB 以下时开启对应的 A 侧下拉；手册所述机制是检测电压门限，不是靠外部输入驱动电流判向，也不需外部方向控制；厂家未注明；条件 已上电且 EN（5）为高电平。；来源 SPEC2026040200126.pdf，第 10 页；SPEC2026040200126.pdf，第 3 页
- **NCA9617A-DMSR · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 否。手册所述机制是按端口电压状态自动传递低电平，不以外部输入驱动电流判向，也无需外部选择方向。A 侧（SCLA、SDAA）低于 0.3×VCCA 时，开启对应 B 侧（SCLB、SDAB）的下拉；B 侧先下降且低于 0.4 V 时，开启对应 A 侧的下拉；厂家未注明；条件 器件已完成上电且 EN 为高。；来源 Spec2025060400103.pdf，第 9 页

### 方向控制
工况、单位、数值属性或可比条件未统一，分别列示：
- **PCA9617ADP · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 否。PCA9617ADP 无 DIR 或等效方向选择引脚。EN（5 脚）为高电平有效的缓冲器使能输入，不用于选择转换方向；厂家未注明；来源 SPT2020061315946.pdf，第 5 页；SPT2020061315946.pdf，第 2 页；SPT2020061315946.pdf，第 6 页
- **TCA9617BDGKR · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 否。无 DIR 或等效方向控制引脚。EN（5）是高有效中继器使能输入，不选择转换方向；厂家未注明；来源 SPEC2026040200126.pdf，第 3 页；SPEC2026040200126.pdf，第 10 页
- **NCA9617A-DMSR · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 否。不需要外部驱动 DIR 或等效方向控制引脚。EN（5 脚）是高电平有效的使能输入，控制缓冲器开启或隔离，不选择 A→B 或 B→A；厂家未注明；来源 Spec2025060400103.pdf，第 3 页；Spec2025060400103.pdf，第 9 页

## 未完成或不适用
- **PCA9617ADP · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 查证失败；查证截止前未核对完整静态特性表，无法确认各端口及 EN 的 VIL 限值和适用工况；厂家未注明
- **PCA9617ADP · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 查证失败；查证截止前未核对完整静态特性表，现有 VIH 表行未保留端口分组，无法确认各端口及 EN 的限值和适用工况；厂家未注明
- **PCA9617ADP · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 查证失败；查证截止前未核对完整静态特性表，无法确认 A、B 两端 VOL 的规格限值及其供电、负载电流和测试条件；典型曲线不能替代规格限值；厂家未注明
- **TCA9617BDGKR · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 查证失败；查证截止前未完成 A、B 两侧总线输入 VIL 表项及其适用条件的核对；厂家未注明；条件 EN：VCCB = 2.2–5.5 V。；来源 SPEC2026040200126.pdf，第 5 页；SPEC2026040200126.pdf，第 3 页
- **TCA9617BDGKR · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 查证失败；查证截止前未完成 A 侧、B 侧及 EN 的 VIH 规格及适用条件的核对；厂家未注明
- **TCA9617BDGKR · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** 查证失败；查证截止前未完成电气规格表核对，不能确认手册是否另列 VOH 规格；厂家未注明；来源 SPEC2026040200126.pdf，第 10 页
- **TCA9617BDGKR · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 查证失败；查证截止前未核对到 A、B 两侧 VOL 的电气规格表项，无法确认 Min/Typ/Max 及对应的供电、负载电流和测试条件；厂家未注明
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证；厂家未注明
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证；厂家未注明
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证；厂家未注明
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证；厂家未注明
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证；厂家未注明
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证；厂家未注明
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证；厂家未注明
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证；厂家未注明
- **PI6ULS5V9617AUEX、PCN-PI6ULS5V9617AUEX · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 查证失败；模型未返回唯一的计划查询项，尚未完成查证；厂家未注明
- **NCA9617A-DMSR · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 查证失败；截止前未核对完整电气特性表的端口分组及适用供电和测试条件，无法逐端口确认 VIL；厂家未注明
- **NCA9617A-DMSR · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 查证失败；截止前未核对完整电气特性表，无法逐端口确认 VIH 及适用供电和测试条件；厂家未注明
- **NCA9617A-DMSR · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 查证失败；截止前仅取得部分 VOL 表格行，未核对完整端口分组及全部供电、负载电流和测试条件，无法逐端口完整确认；厂家未注明
- **TPT29617X-VS1R-S · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论；厂家未注明
- **TPT29617X-VS1R-S · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论；厂家未注明
- **TPT29617X-VS1R-S · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论；厂家未注明
- **TPT29617X-VS1R-S · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论；厂家未注明
- **TPT29617X-VS1R-S · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论；厂家未注明
- **TPT29617X-VS1R-S · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论；厂家未注明
- **TPT29617X-VS1R-S · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 查证失败；结果缺少本手册中已读取的完整证据或有效结论；厂家未注明
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 根据手册所述功能，是否属于信号电平转换器件（电平移动器或 level translator）？** 待确认；TPT29617A-VS1R：是，属于双通道双向 I²C 总线电平转换器，兼具中继功能；TPT29617A-VS1R-S：现有手册证据无法确认该订购型号是否适用上述功能描述；厂家未注明；来源 Spec2026041700167.pdf，第 10 页；Spec2026041700167.pdf，第 19 页
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 列出各适用封装的全部信号输入引脚名称及编号，包括可作为输入的双向引脚。** 待确认；前置查证未确认，本字段待确认；厂家未注明
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 列出各适用封装的全部信号输出引脚名称及编号，包括可作为输出的双向引脚。** 待确认；前置查证未确认，本字段待确认；厂家未注明
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 各信号端口作为输入时的 VIL 是多少？区分端口并保留适用供电和测试条件。** 待确认；前置查证未确认，本字段待确认；厂家未注明
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 各信号端口作为输入时的 VIH 是多少？区分端口并保留适用供电和测试条件。** 待确认；前置查证未确认，本字段待确认；厂家未注明
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 各信号端口作为输出时的 VOH 是多少？如未规定，区分未列规格与器件不主动驱动高电平；保留适用供电和测试条件。** 待确认；前置查证未确认，本字段待确认；厂家未注明
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 各信号端口作为输出时的 VOL 是多少？区分端口并保留适用供电、负载电流和测试条件。** 待确认；前置查证未确认，本字段待确认；厂家未注明
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 是否支持开漏（OD）输出？区分器件输出级本身的行为与仅兼容外部开漏总线，指出相关引脚名称或编号。** 待确认；前置查证未确认，本字段待确认；厂家未注明
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 方向识别是否依靠外部输入驱动电流？按手册所述区分电流判向、按信号状态自动判向和外部方向控制，指出相关引脚名称或编号。** 待确认；前置查证未确认，本字段待确认；厂家未注明
- **TPT29617A-VS1R-S、TPT29617A-VS1R · 转换方向是否需要外部驱动 DIR 或等效方向控制引脚？注明相关引脚名称或编号，区分方向控制与使能。** 待确认；前置查证未确认，本字段待确认；厂家未注明

### 覆盖及执行提示
- 缺少就绪原题手册：doc-c5bdf4f96020a08b4e4ac45603572c95: not ingested