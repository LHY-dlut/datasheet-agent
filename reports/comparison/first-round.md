# 双服务答案正确性小样本评测

A：本服务 Agent；B：简易版 MCP 直接调用。探索性样本，非正式 test 集结论。

共同样本 8 题；准备检查排除 0 题。
模型：tool_self_ds_v4_flash；裁判：yjq-minimax-m3-openai；只评答案正确性，不评引用和工具次数。

通过率：A 100.0%；B 75.0%。问答失败计入分母。

| ID | 原 split | A | B | 配对结果 |
|---|---|---|---|---|
| 1 | tuning | pass | pass | 双方通过 |
| 7 | tuning | pass | pass | 双方通过 |
| 9 | test | pass | pass | 双方通过 |
| 14 | tuning | pass | pass | 双方通过 |
| 42 | tuning | pass | 未完成/错误/待评 | A 通过 B 未通过 |
| 49 | tuning | pass | pass | 双方通过 |
| 54 | test | pass | partial | A 通过 B 未通过 |
| 64 | tuning | pass | pass | 双方通过 |

## 题目 1

请根据物料代码 003060100051 的《SPEC2025111900060.pdf》器件手册回答：在VCC为1.8V条件下，该器件的典型静态电流是多少？当VCC升至5V时，典型静态电流又会变为多少？

### A

我已经找到了相关数据。让我核对一下这两个关键数据点的完整原文。

检索结果已经很清晰地给出了答案。让我确认这两个关键条目：

从检索结果中，在 **Electrical Characteristics（电气特性）表格**（第6页）中找到了以下内容：

1. **VCC = 1.8V 时**: Supply Current (Icc)，条件为 "WDI and MR unconnected (VCC=1.8V)"，**Typ = 2.2 μA**，Max = 10 μA

2. **VCC = 5V 时**: Supply Current (Icc)，条件为 "WDI and MR unconnected (VCC=5V)"，**Typ = 6 μA**，Max = 15 μA

这些信息已经非常清晰，让我将其汇总回答。

---

根据物料代码 003060100051 对应的《SPEC2025111900060.pdf》器件手册（document_id=doc-c31c9f1aaad9236fd11676315b239a5c），该手册为 **TPV6823C 低电压监控电路（带看门狗和手动复位）**。

关于静态电流（Supply Current，ICC）的典型值，数据来自 **Electrical Characteristics（电气特性）表格**（手册第 6 页）：

| VCC 条件 | 静态电流 ICC |
|---------|------------|
| **1.8 V**（WDI 和 MR 悬空）| **Typ = 2.2 μA**（Max = 10 μA）|
| **5 V**（WDI 和 MR 悬空）| **Typ = 6 μA**（Max = 15 μA）|

**回答汇总：**
- 当 **VCC = 1.8V** 时，该器件的典型静态电流为 **2.2 μA**。
- 当 **VCC升至 5V** 时，典型静态电流变为 **6 μA**。

（测试条件：WDI 和 MR 输入端悬空；来源：手册 Electrical Characteristics 表，第 6 页。）

pass：候选答案完整准确地回答了问题：VCC=1.8V时典型静态电流为2.2µA，VCC=5V时为6µA，同时附带最大值和条件说明，与参考答案完全吻合。

### B

在静态电流参数表中，ICC 的测试条件为 WDI 与 MR 引脚悬空（未连接）。
当 VCC = 1.8 V 时，静态电流 ICC 的典型值为 2.2 μA，最大值为 10 μA。
当 VCC = 5 V 时，静态电流 ICC 的典型值为 6 μA，最大值为 15 μA。
根据 SPEC2025111900060 手册电气参数表，器件静态电流在 VCC = 1.8 V 条件下的典型值为 2.2 μA；当 VCC 升至 5 V 时，典型静态电流变为 6 μA。上述数值均基于 WDI 与 MR 引脚悬空（未连接）的测试条件，对应最大静态电流分别为 10 μA（1.8V）与 15 μA（5V）。

pass：候选答案完整覆盖了问题所问的两个典型静态电流值，并额外提供了最大值参数，与参考完全一致，判定为通过。

## 题目 7

请根据物料代码 044050400034 的《20160818023428littelfuse_fuse_501_datasheet.pdf.pdf》器件手册回答：在75°C环境温度下连续工作时，一个15A的501系列保险丝的实际工作电流应为多少安培？

### A

我已确认了手册中的关键信息。

## 回答

根据手册 document_id=doc-df9cbc583adab988874b9c8f9057be32 中的 **"Temperature Re-rating Curve"（温度重新降额曲线）**（第2页，"Applications"章节）：

手册明确指出：

> Note: 1. Re-rating depicted in this curve is in addition to the standard re-rating of 20% for continuous operation.
> **Example: For continuous operation at 75 degrees celsius, the fuse should be rerated as follows:**
> $$\left[ (0.80)(0.85) \right]_{BA} = (0.68)$$

即：
- **0.80** = 标准连续运行20%降额系数（1 − 20%）
- **0.85** = 75°C时温度重新降额曲线对应的百分比（曲线中插入值）
- **0.68** = 合并后的总降额系数（0.80 × 0.85）

**计算：**
对于额定 **15 A** 的 501 系列保险丝，在 **75°C** 环境温度下连续工作的实际工作电流为：

$$15\ \text{A} \times 0.68 = \boxed{10.2\ \text{A}}$$

---

**结论：** 一个15A的501系列保险丝在75°C环境温度下连续工作时，其实际允许的工作电流应为 **10.2 A**。

引用来源：手册第2页 "Applications" 章节中的 Temperature Re-rating Curve 及示例说明。

pass：候选答案准确引用了手册中的温度重新降额曲线示例，正确识别了0.80（连续工作降额）和0.85（75°C温度系数）两个降额因子，最终计算15A×0.68=10.2A与参考答案完全吻合。

### B

501系列保险丝采用100%无铅、RoHS及无卤设计，用于高工作环境温度电路中过流保护，最高工作环境温度可达150°C（Littelfuse 501系列手册）。
手册中温度降额曲线说明指出：该曲线所示的降额是在标准连续运行20%降额（即0.80系数）之外的附加降额。
Littelfuse 501系列手册给出的明确示例：「For continuous operation at 75 degrees celsius, the fuse should be rerated as follows: I=(0.80)(0.85)I=(0.68)I」，即75°C下连续工作的温度降额系数约为0.85，结合标准连续运行降额系数0.80，总计降额系数为0.68。
另一份主机厂保险丝手册（125/OC FUSE，15A/24-32V版本）给出的工作温度范围为-55°C至+125°C，与本问题使用的Littelfuse 501系列手册（-55°C至+150°C）略有差异，但两份手册均覆盖75°C环境温度条件。
本问题计算完全基于Littelfuse 501系列手册Page 2温度降额曲线给出的明确示例公式。
根据Littelfuse 501系列手册温度降额曲线给出的示例，在75°C环境温度下连续工作时，应按总降额系数0.68（=0.80标准连续运行降额×0.85温度降额）计算。因此一个15A的501系列保险丝在75°C下连续工作的实际工作电流应为：15A × 0.68 = 10.2安培。

pass：候选答案的核心计算和结论与参考答案完全一致：采用0.80（连续运行）×0.85（75°C温度系数）=0.68的总降额系数，15A×0.68=10.2A。答案中额外的RoHS/无卤等描述虽非必需，但未引入错误信息。

## 题目 9

请根据物料代码 006010200024 的《Spec2023091200151.pdf》器件手册回答：检查该器件SDA和SCL管脚的电气特性：是否为OC（Open-Collector）/OD（Open-Drain）输出管脚，或是否为I2C/SMBus标准接口管脚。请说明管脚类型和具体信号类型。

### A

我已经收集到了所有关键信息。现在总结回答这个问题。

根据器件手册文档 **doc-1c8cea2f25060738da7fe57ecb853aba**（物料代码 006010200024，品牌型号 GT24C256B-2GLI-TR，2-Wire 串行 EEPROM，文件 Spec2023091200151.pdf）的内容，关于 SDA 和 SCL 管脚的电气特性回答如下：

---

## 结论

### 1. SDA 管脚（Pin 5）

**类型：开漏（Open-Drain / OD）输出管脚**

依据文档内容（第 5 页，"SDA" 小节）：
> "The SDA is a bi-directional pin used to transfer addresses and data into and out of the device. **The SDA pin is an open drain output** and can be wired with other open drain or open collector outputs. However, the SDA pin requires a **pull-up resistor** connected to the power supply."

- **管脚属性**：双向（Bi-directional），引脚定义表中 I/O 标记为 **I/O**（第5页，Pin Definition 表，Pin No. 5）
- **具体信号类型**：Serial Address and Data Input and Data Output（串行地址/数据输入与数据输出）
- **电气类型**：**Open-Drain（开漏）/ OD 输出**，可与其他开漏或开集（Open-Collector）输出并联，但**必须外接上拉电阻**到电源。

### 2. SCL 管脚（Pin 6）

**类型：输入（Input）管脚，非开漏/开集输出**

依据记号：
- 引脚定义表（第 5 页，Pin Definition 表，Pin No. 6）：**I/O = I**，定义为 **"Serial Clock Input"（串行时钟输入）**。
- 手册描述其为时钟输入："This input clock pin is used to synchronize the data transfer to and from the device."（第 5 页，"SCL" 小节）

所以 SCL 是**输入时钟引脚**，不属于 OC/OD 输出类型。

---

### 2. 是否为 I2C / SMBus 标准接口管脚

**是的**。该器件支持标准两线总线（2-wire bus）协议：

- 手册第 6 页 "5. Device Operation" 明确说明：*"The GT24C256B serial interface supports communications using **industrial standard 2-wire bus protocol, such as I2C**."*
- 手册第 6 页 "5.1 2-WIRE Bus" 描述：**SDA（串行数据）与 SCL（串行时钟）**构成两线总线，由 Master 设备产生 SCL 并控制总线访问，GT24C256B 为 **Slave（从机）** 设备。

因此，SDA 与 SCL 为标准 **I2C（2-Wire）接口**管脚；其中 SDA 为 **Open-Drain（开漏）/ OD 输出**，SCL 为时钟**输入**。

（注：手册中未提及 SMBus，仅提及 I2C 及通用 industrial standard 2-wire bus protocol。）

pass：候选答案准确识别了SDA为双向开漏输出（Pin 5），需外接上拉电阻；SCL为串行时钟输入（Pin 6）；并明确器件支持标准2-wire（I2C）总线协议。与参考答案完全吻合，且额外提供了管脚定义和协议细节，无事实性错误。

### B

SDA为双向引脚，用于地址和数据输入、数据输出；引脚类型为 open drain（开漏）输出，可与其它开漏或开集电极输出连接在同一总线上，且必须外接连接到电源的上拉电阻。
SCL为串行时钟输入引脚，用于同步器件与主机之间的数据传输。
该器件支持工业标准两根线（2-wire）总线协议，即I2C协议；SCL输入的默认状态为零。
设备为从机（Slave），主机通过产生SCL时钟并发送起始（Start）/停止（Stop）条件控制总线访问。
SDA和SCL均遵循I2C兼容的双向数据/时钟时序，具有噪声抑制时间（T噪声抑制：Slow模式最长100ns，Fast模式最长50ns）等电气特性。
该器件GT24C256B的SDA管脚为双向开漏（Open-Drain）输出管脚，属于OC/OD型输出，必须上拉电阻连接至电源方能正常工作；SCL为串行时钟输入引脚。该器件遵循工业标准两根线总线协议（即I2C标准总线接口），其中SDA为串行数据线（双向I/O），SCL为串行时钟线（输入）。因此SDA和SCL均为标准的I2C总线接口管脚。

pass：候选答案正确回答了SDA为双向开漏输出管脚、SCL为串行时钟输入管脚、器件支持I2C标准2-wire总线协议等核心问题，与参考答案的gold_answer高度吻合。额外提及的上拉电阻需求和噪声抑制时间虽非必需但不构成错误。唯一小遗漏是未明确标注Pin 5和Pin 6的管脚编号，属于次要细节遗漏。

## 题目 14

请根据物料代码 003060100051 的《SPEC2025111900060.pdf》器件手册回答：这个器件的类型是什么？是EPLD、FPGA、CPLD还是其他类型？请明确回答器件类型。

### A

我已经获得了 Description 部分的完整内容，可以明确回答用户的器件类型问题了。

根据文档内容，这份手册描述的是 **TPV6823C** 器件。从检索到的手册内容可以明确判断器件类型：

依据如下：

1. **手册标题**（第1页）：**"Low-Voltage Supervisory Circuit with Watchdog and Manual Reset"**（带看门狗和手动复位的低压监控电路）

2. **Description 章节**明确指出（第1页）：
   - "The TPV6823C is a **supervisory circuit** that monitors power supply voltage levels and provides a power-on reset signal."（TPV6823C 是一种**监控电路**，用于监测电源电压并提供上电复位信号。）

3. 该器件具备的功能：
   - 监测电源电压、提供上电复位信号（power-on reset）
   - 片上看门狗定时器（watchdog timer）
   - 手动复位输入（manual reset input）
   - 固定复位/看门狗超时时间（200 ms / 1.6 sec）
   - 采用 SOT23-5 封装，功耗仅约 2.2 μA

**结论：该器件既不是 EPLD、FPGA，也不是 CPLD（可编程逻辑器件），而是监控电路（supervisory circuit）**，具体类型为**带看门狗和手动复位的低压监控电路（Low-Voltage Supervisory Circuit with Watchdog and Manual Reset）**。

参考页码：第 1 页（Description 章节，chunk-9af63ea0ad1d2bb62de38108）；文档大纲部分（Title：sec-96253bbd15f655c2295c）。

pass：候选答案准确回答了器件类型问题：TPV6823C是低压电源监控电路（Supervisory Circuit），不属于EPLD/FPGA/CPLD等可编程逻辑器件。与参考答案在核心结论和限定描述上完全吻合，额外提供的功能细节未引入与原文矛盾的错误。

### B

该器件为 3PEAK 公司的 TPV6823C，器件手册标题明确标注为「Low-Voltage Supervisory Circuit with Watchdog and Manual Reset」，即低电压监控电路（带看门狗与手动复位）。
器件应用于电源电压监控（引脚 VCC 为被监控的电源电压），并提供看门狗功能，时序参数包含 WDI（看门狗输入）脉冲宽度 PW_WD（最小值 50 ns）。
产品家族表列出多种阈值电压型号（如 1.58V、1.67V、2.63V、2.93V、4.63V 等），均为电压监控型器件。
器件封装为 SOT23-5，包含电源监控、看门狗和手动复位电路，属于通用的模拟/混合信号监控类集成电路。
手册内容未涉及可编程逻辑器件（PLD）相关特性，如查找表、逻辑单元、CLB、可配置互连等均不存在。
该器件（物料代码 003060100051，型号 TPV6823C）的类型是低压监控电路（Low-Voltage Supervisory Circuit），具体为带看门狗（Watchdog）和手动复位（Manual Reset）功能的电源监控集成电路，不属于 EPLD、FPGA 或 CPLD 中的任何一种可编程逻辑器件，也不属于其他可编程逻辑类型。

pass：候选答案准确识别了器件类型为Low-Voltage Supervisory Circuit with Watchdog and Manual Reset，并明确排除了EPLD/FPGA/CPLD，与参考答案完全吻合，判定为通过。

## 题目 42

请根据物料代码 003060100051 的《SPEC2025111900060.pdf》器件手册回答：在VCC为5V且WDI和MR引脚未连接的条件下，该器件的典型功耗是多少？

### A

我已经确认了相关信息。根据手册《SPEC2025111900060.pdf》中 Electrical Characteristics（电气特性）表格的数据：

## 回答

在 **VCC = 5V** 且 **WDI 和 MR 输入引脚未连接（unconnected）** 的条件下，该器件（TPV6823C）的电源电流（Supply Current, I_CC）典型值为：

- **Typ：6 μA**（最大值 Max：15 μA）

来源：器件手册《SPEC2025111900060.pdf》**Electrical Characteristics（电气特性）** 表格，第 6 页（对应 chunk-1ba95905b705607ad06d3df1，section_id: sec-74ed067cf90eba673330）。

---

需要说明的是，手册中给出的参数是以 **电源电流 I_CC（Supply Current）** 表示的典型功耗指标，而非直接的功率值（Power）。若按功耗 P = VCC × I_CC 计算，则典型功耗约为 **5V × 6μA = 30 μW**（此为根据典型电流换算的估算值，手册原文仅标注典型电流值 6 μA）。

另外手册 Features 中提到的"Low-Power Consumption: 2.2 μA"是在 **VCC=1.8V** 条件下的典型供电电流（对应 Electrical Characteristics 表中 WDI 和 MR 未连接、VCC=1.8V 的行，Typ 2.2 μA）；而在您指定的 **VCC=5V** 条件下，典型供电电流为 **6 μA**。

pass：候选答案与参考答案完全吻合：给出了手册中的典型电源电流6 µA，并通过P=V×I推导出功耗30 µW。额外补充的Max值和VCC=1.8V情况不影响正确性。整体回答准确、完整。

### B

未取得答案

answer_error：ValueError: MCP business error: subagent 无法提取期望 json 结果

## 题目 49

请根据物料代码 003010200242 的《SPT202105247875849.pdf》器件手册回答：在TPS7A8400A芯片使用BIAS供电、输入电压为1.1V、输出电压为0.8V、负载电流为3A的条件下，该芯片的压差电压典型值和输出噪声电压典型值分别是多少？

### A

我已经获得了输出噪声的详细证据。现在让我获取包含了压差电压数据的正确chunk。搜索结果中压差电压匹配的chunk_id是包含"V_IN = 1.1 V, V_BIAS = 5 V"的那一项。

从最初的检索结果显示，匹配压差电压（V_DO: V_IN=1.1V, V_BIAS=5V, I_OUT=3A）的记录在chunk结果中（虽然没有给出完整的chunk_id，但数据非常清晰）。让我据此给出完整回答。

根据手册内容，我已获得了完整信息：

---

根据《SPT202105247875849.pdf》器件手册 **第6.6节 "Electrical Characteristics: TPS7A8400A"（第7页）** 中，针对 **TPS7A8400A芯片** 在 **BIAS供电、输入电压1.1V、输出电压0.8V、负载电流3A** 条件下的数据如下：

### 1. 压差电压（Dropout Voltage, V_DO）

在测试条件 **V_IN = 1.1 V, V_BIAS = 5 V, I_OUT = 3 A, V_FB = 0.8 V - 3%** 下：

| 参数 | MIN | TYP | MAX | 单位 |
|------|-----|-----|-----|------|
| 压差电压 V_DO | 110 | **110** | 180 | mV |

> **典型值：110 mV**

### 2. 输出噪声电压（Output Noise Voltage, V_n）

在测试条件 **BW = 10 Hz to 100 kHz, V_IN = 1.1 V, V_OUT = 0.8 V, V_BIAS = 5.0 V, I_OUT = 3 A, C_NR/SS = 100 nF, C_FF = 10 nF, C_OUT = 47 μF || 10 μF || 10 μF** 下：

| 参数 | MIN | TYP | MAX | 单位 |
|------|-----|-----|-----|------|
| 输出噪声电压 V_n | 4.4 | **4.4** | 4.4 | μV_RMS |

> **典型值：4.4 μV_RMS**

---

**总结：**

在给定条件下（BIAS = 5V、V_IN = 1.1V、V_OUT = 0.8V、I_OUT = 3A）：
- **压差电压典型值 = 110 mV**（来源：第6.6节电气特性表，第7页）
- **输出噪声电压典型值 = 4.4 μV_RMS**（来源：第6.6节电气特性表，第7页；带宽 10 Hz–100 kHz）

两种参数的典型值均已通过手册电气特性表中的对应测试条件确认匹配。

pass：候选答案准确提供了TPS7A8400A在指定条件下的压差电压典型值（110 mV）和输出噪声电压典型值（4.4 µV_RMS），数值、单位、条件均与参考金标准完全匹配，判定为通过。

### B

压差电压规格（VDO）：测试条件为 VIN = 1.1 V、VBIAS = 5 V、IOUT = 3 A、VFB = 0.8 V – 3%，典型值为 110 mV，最大值为 180 mV。该条件与问题中的 BIAS 供电、VIN=1.1V、VOUT=0.8V、IOUT=3A 完全对应。
输出噪声电压规格（Vn）：测试条件为带宽 10 Hz 至 100 kHz、VIN = 1.1 V、VOUT = 0.8 V、VBIAS = 5.0 V、IOUT = 3 A、CNR/SS = 100 nF、CFF = 10 nF、COUT = 47 μF ∥ 10 μF ∥ 10 μF，典型值为 4.4 μVRMS。该条件与问题条件完全对应。
手册中另列出其余条件下的压差与噪声值，例如 VIN = 1.4 V、IOUT = 3 A、VFB = 0.8 V – 3% 时压差典型值为 155 mV（最大 250 mV），其余噪声条件（如 VOUT = 5.0 V）为 7.7 μVRMS，但这些不在本次问题指定的工况内。
手册未对「仅绑定压差与噪声各自独立测量所用外部电容配置以外的任意电容组合」做明确说明，表中噪声典型值是在 CNR/SS=100 nF、CFF=10 nF、COUT≈67 μF 的组合下测得。
在 TPS7A8400A 使用 BIAS 供电、VIN=1.1V、VOUT=0.8V、IOUT=3A 条件下：①压差电压（VDO）典型值为 110 mV（最大 180 mV）；②输出噪声电压（Vn，带宽 10 Hz～100 kHz）典型值为 4.4 μVRMS。以上两值均由器件手册中与问题条件完全匹配的电气特性表给出。

pass：候选答案准确匹配参考答案中的全部关键事实：压差电压典型110mV/最大180mV、噪声电压典型4.4µVRMS，并给出了对应的完整测试条件。无任何实质性错误，附加信息（其他条件下的数值）不影响正确性。

## 题目 54

请根据物料代码 003030200180 的《NewItemSSCM202112022961782.pdf》器件手册回答：请详细查看规格书，列出该器件所有可能作为输出或具有特殊输入特性的管脚类型，包括：1. 是否为Open-Drain (OD) 或 Open-Collector (OC) 类型的输出管脚？2. 输入管脚是否带有内部下拉电阻？3. 该器件是否有I2C、SMBus、PMBus等总线接口管脚？请给出具体的管脚编号或管脚名称，并标注对应的管脚功能类型。

### A

I now have a comprehensive picture of the pin descriptions table for the **XDPE152C4D Digital Multi-phase Controller**. Let me verify the complete pin list by reading the full pin table once more to confirm I have all pins. I have gathered data on most pins across pages 9-12. Let me consolidate what I've found.

Based on my extensive search of the document, here is the complete analysis of the XDPE152C4D (the device in the file **NewItemSSCM202112022961782.pdf** for material code 003030200180):

---

## 器件手册分析结论

该器件为 **XDPE152C4D Digital Multi-phase Controller（数字多相控制器）**，48 引脚 QFN 封装。以下为分析结果：

### 1. Open-Drain (OD)/Open-Collector 类型输出管脚

根据手册「4 Pin descriptions」(Table 3) 明确标注了以下 **Open Drain（开漏）** 类型管脚：

| 管脚号 | 管脚名称 | I/O | 类型 | 功能 |
|--------|----------|-----|------|------|
| **Pin 13** | **SDA** | I/O | **Open Drain** | SMBus/I2C 双向串行数据接口 |
| **Pin 14** | **SCL** | I/O | **Open Drain** | SMBus/I2C 双向串行时钟接口 |
| **Pin 15** | **MP_SMBALERT#** | O | **Open Drain/CMOS** | 多功能：SMBALERT#信号 / LPM#使能 / BVREN / GPIO |
| **Pin 16** | **AVRRDY** | O | **Open Drain** | 电压调节器"Ready"输出信号（Loop A），需外部1KΩ上拉电阻 |
| **Pin 18** | **VRHOT#** | O | **Open Drain** | 低电平激活的外部温度指示 |
| **Pin 19** | **MP_PINALRT#** | O | **Open Drain/CMOS** | 多功能引脚（PINALRT# 或 PCRIT# 或 GPIO） |
| **Pin 20** | **MP_BVRRDY** | I/O | **Open Drain/CMOS** | Loop B 的"Ready"输出信号（多功能，可配置为 FAULT2） |
| **Pin 22** | **VDIO** | I/O | **Open Drain** | SVID 双向数据接口 |
| **Pin 23** | **VALRT#** | O | **Open Drain** | SVID 激活低位 ALERT# 信号 |
| **Pin 24** | **MP_IMON** | I/O | **Open Drain/CMOS/Analog** | 多功能引脚（IMON/FAULT1/PICAL 输出、BVREN输入、GPIO） |
| **Pin 41** | **MP_FAULT1** | O | **Open Drain/CMOS** | 多功能引脚（FAULT1/PICAL/GPIO） |

**Note 5**（第18页）也明确说明：*"When used as an input, these pins should not be left open, in most applications it will be driven by an open drain driver with an external pull-up resistor."*

### 二、带内部下拉电阻的输入管脚

手册中**没有查到任何管脚明确标注"内部下拉电阻（internal pull-down resistor）"**。手册仅在 **7.2 Power-up configuration** 中提到：
> "the PWM outputs are held in high impedance (Hi-Z) state, **allowing board pull-up or pull-down resistors** to set the correct default levels..."

即：该器件的 PWM 输出在配置期间处于高阻态，**依靠板上外部上拉/下拉电阻**来确定静态输入信号的默认电平，而非内部下拉电阻。

ISEN（电流采样）、PSYSP/PSYSN、XADDR 等输入均为 **Analog（模拟）** 类型输入（ISEN 内部有集成 1kΩ 电阻用于电流采样网络，Pin 25 提及），但**不是**数字输入的内部下拉电阻配置。因此结论：**该器件无内部下拉电阻管脚**，所用默认电平设置依赖外部电阻。

### 三、总线接口管脚（I2C / SMBus / PMBus / SVID）

该器件共有**两套通信总线接口**：

**① SMBus/I2C 接口**（用于 PMBus）/ SVID 接口：
| 管脚号 | 管脚名 | 方向 | 类型 | 总线功能 |
|---------|--------|------|------|----------|
| Pin 13 | SDA | I/O | Open Drain | SMBus/I2C 双向串行**数据**线（PMBus） |
| Pin 14 | SCL | I/O | Open Drain | SMBus/I2C 双向串行**时钟**线（PMBus） |
| Pin 15 | MP_SMBALERT# | O | OD/CMOS | SMBALERT#（PMBus 告警输出，可复用） |
| Pin 42 | XADDR | I | Analog | 通过外部电阻设定 I2C 地址 / SVID 地址 |

**② SVID 总线接口**（Intel VR13/VR13HC/VR14 协议）：
| 管脚号 | 管脚名 | 方向 | 类型 | 功能 |
|--------|--------|------|------|------|
| Pin 21 | VCLK | I | CMOS | SVID 时钟接口 |
| Pin 22 | VDIO | I/O | Open Drain | SVID 双向数据接口 |
| Pin 23 | VALRT# | O | Open Drain | SVID 激活低位 ALERT# 信号 |

依据文档 section **8.16 SVID interface**（第54页）与 **8.17 SMBus/I2C interface**（第56页）：
> "The controller is compliant with the Intel™ VR13/VR13HC/VR14 SVID protocol through serial interface pins **VCLK, VDIO and VALRT#**."
> "All operating parameters in the XDPE152C4 controller are configurable via the SMBus/I2C serial interface (**SDA, SCL**)."

---

### 总结

1. **Open-Drain 输出管脚确认存在**：SDA(13)、SCL(14)、MP_SMBALERT#(15)、AVRRDY(16)、VRHOT#(18)、MP_PINALRT#(19)、MP_BVRRDY(20)、VDIO(22)、VALRT#(23)、MP_IMON(24)、MP_FAULT1(41)。其中部分标注为 "Open Drain/CMOS" 或 "Open Drain/CMOS/Analog" 表示可配置为开漏或推挽输出。

2. **无内部下拉电阻**：手册未标注任何输入管脚内置下拉电阻，所有静态输入电平需靠板上外部上拉/下拉电阻设定。

3. **总线接口管脚确认存在**：
   - **SMBus/I2C/PMBus**: SDA(13)、SCL(14)、MP_SMBALERT#(15)、XADDR(42)
   - **SVID**: VCLK(21)、VDIO(22)、VALRT#(23)

以上信息均出自文档 **Section 4 "Pin descriptions"（第9-12页 Table 3）** 及 **Section 8.16/8.17（第54-56页）**、**Section 7.2（第19页）**。

---

如您需要，我可以进一步展开某个具体管脚的详细电气特性或连接建议。

pass：候选答案准确且完整地列出了XDPE152C4D的全部固定Open-Drain管脚（SDA/SCL/AVRRDY/VRHOT#/VDIO/VALRT#）及所有可配置Open-Drain/CMOS多功能管脚（Pin 15/19/20/24/41），明确指出无内部下拉电阻，并对SMBus/I2C/PMBus与SVID两类总线均做了正确区分，整体与参考答案高度一致，无事实错误。

### B

该器件为 Infineon XDPE152C4D 数字多相控制器（12 相双环稳压器，48 脚 QFN）。
【Open-Drain 输出型管脚】根据表 3 Pin descriptions：SDA（I/O，Open Drain）、SCL（I/O，Open Drain）、VDIO（I/O，Open Drain）、AVRRDY（O，Open Drain）、VRHOT#（O，Open Drain）、VALRT#（O，Open Drain）；另有复合型 MP_SMBALERT#（O，Open Drain/CMOS）、MP_PINALRT#（O，Open Drain/CMOS）、MP_BVRRDY（I/O，Open Drain/CMOS）、MP_IMON（I/O，Open Drain/CMOS/Analog）、MP_FAULT1（O，Open Drain/CMOS）。
手册中未提及任何 Open-Collector（OC）类型管脚，输出类管脚均为 CMOS、Open-Drain 或 Open-Drain/CMOS 复合类型。
【内部下拉电阻】规格书全文未给出输入管脚带内部下拉电阻的说明；手册 Note 5 反而指出 SDA/SCL/VDIO/MP_BVRRDY/MP_IMON 等作为输入时不应悬空，通常需由漏极开路驱动并接外部上拉电阻。因此未发现任何内置下拉电阻（inputs 无片上 pull-down）。
【总线接口管脚】I2C/SMBus/PMBus 物理接口管脚为 SDA 与 SCL（均为 I/O，Open Drain）；PMBus 基于该 I2C/SMBus 接口工作，PMBus 告警输出为 MP_SMBALERT#（SMBALERT# Alert output）；I2C 从机地址通过 XADDR（pin 42，Analog 输入）接 1% 电阻到 GND 设定；另有 SVID 串行接口管脚 VCLK（输入）、VDIO（I/O，Open Drain）、VALRT#（O，Open Drain）。
多功能可配置 IO（output 类型可编程为 driven 或 open drain，极性可编程）：MP_SMBALERT#、AVRRDY、VRHOT#、MP_PINALRT#、MP_BVRRDY、MP_IMON、MP_FAULT1 等。
不确定项：规格书中未明确标注具体的物理引脚编号（仅个别如 XADDR=pin 42、SVID=VCLK/VDIO/VALRT# 提及引脚名）；内部下拉电阻信息手册未涉及，故判定为未内置内部下拉电阻（依据不足项已如实标注）。
针对物料 003030200180（XDPE152C4D）：共计 11 个输出/I/O 管脚具有 Open-Drain 特性，分别是 SDA（I/O，OD）、SCL（I/O，OD）、VDIO（I/O，OD）、AVRRDY（O，OD）、VRHOT#（O，OD）、VALRT#（O，OD）、MP_SMBALERT#（O，OD/CMOS）、MP_PINALRT#（O，OD/CMOS）、MP_BVRRDY（I/O，OD/CMOS）、MP_IMON（I/O，OD/CMOS/Analog）、MP_FAULT1（O，OD/CMOS）；器件未定义 Open-Collector 类型管脚。关于输入内部下拉：规格书未声明任何输入管脚带内部下拉电阻——手册 Note 5 反而强调 SDA/SCL/VDIO/MP_BVRRDY/MP_IMON 等漏极开路管脚用作输入时须由外部上拉电阻驱动、不可悬空，故可判定器件输入管脚不依靠内部下拉电阻，需外部上拉。关于总线接口：器件具备 I2C/SMBus/PMBus 接口（SDA、SCL，I/O，Open Drain，支持 1MHz、1.8/3.3V 电平），PMBus 告警由 MP_SMBALERT# 输出，I2C 从机地址通过 XADDR（pin 42）外接 1% 电阻编程；此外还具备 SVID 接口（VCLK 输入、VDIO I/O Open Drain、VALRT# 输出 Open Drain）。具体物理封装引脚编号除 XADDR=pin42 外手册未逐针标注，相关编号无法完整确定；内部下拉电阻相关信息手册未涉及，据此判断无自动内置下拉。

partial：候选答案正确识别了所有相关管脚名称、类型和总体结论（无OC、无内置下拉、有I2C/SMBus/PMBus和SVID接口），但绝大多数管脚的具体物理编号未给出，且错误地声称规格书未列出引脚编号。管脚编号虽非强制项（题目允许编号或名称），但参考答案明确给出，候选答案遗漏较多且包含事实错误，故判为部分正确。

## 题目 64

请根据物料代码 003060100051 的《SPEC2025111900060.pdf》器件手册回答：查询器件手册，针对复位功能给出以下参数： 1. 对于复位输入（若该器件接收复位信号）：复位引脚的输入高电平阈值（VIH）、输入低电平阈值（VIL）、最小复位脉冲宽度（t_RST_MIN）、复位信号的上升/下降时间要求（tr、tf）、上电复位极性要求（高电平有效或低电平有效）、以及复位引脚内部上拉或下拉电阻。 2.对于复位输出（若该器件产生复位信号）：复位引脚的输出高电平（VOH）、输出低电平（VOL）、复位输出脉冲宽度、输出上升/下降时间（tr、tf）、以及输出驱动能力。

### A

I now have all the reset-related electrical characteristic data available in the datasheet. Let me compile the complete reset parameter information.

Based on my thorough search of the Electrical Characteristics table and reset-related sections in document `doc-c31c9f1aaad9236fd11676315b239a5c` (the TPV6823C Low-Voltage Supervisory Circuit datasheet), here are the reset parameters found:

## 1. 复位输入（MR — Manual Reset Input，低电平有效）

该器件**接收复位信号**，复位输入为 **MR（\overline{MR}）手动复位输入引脚**，Pin 3（Table 1, page 4）。

据检索到的 Electrical Characteristics（page 6）及 Pin Functions（page 4）数据：

| 参数 | 数值 | 页码/章节 |
|---|---|---|
| VIH（MR 输入高电平阈值） | ≥ **0.7 × V_CC**（V） | page 6, Electrical Characteristics（V_IH_MR） |
| VIL（MR 输入低电平阈值） | ≤ **0.3 × V_CC**（V） | page 6, Electrical Characteristics（V_IL_MR） |
| 最小复位脉冲宽度 t_PW_MR（MR Input Pulse Width） | ≥ **1 μs** | page 6（t_PW_MR）；Pin Functions page 4 ("forced low for at least 1 μs") |
| 上升/下降时间要求（tr、tf） | **手册未提供** | — |

注：
- **内部上拉电阻 R_PU_MR**：表格中典型值 **50 kΩ**（page 6，R_PU_MR）；而 Pin Functions 表格（page 4）描述为 “features a **65-kΩ** internal pull-up”。两处数值存在差异（Typ 50 kΩ vs 65 kΩ），手册未统一，需以实际应用为准。（page 4 与 page 6）
- **上电复位极性要求**：MR 为**低电平有效**（active-low）。Pin Functions 描述 “This is an active-low input”；Manual Reset Input 章节："when driven low, asserts the reset output"（page 11）。
- MR 带内部上拉电阻，使输入悬空时为高（page 11, Manual Reset Input）。

**其他相关时序参数：**
- **Glitch Rejection（t_GR_MR）**：Typ **100 ns**（page 6）——对快速负向毛刺具有抗扰功能。
- **MR to Reset Delay（t_d_MR）**：Typ 1 µs / Max 6 µs（page 6）。
- **VCC To Reset Delay（t_RD）**：Typ 20 µs（V_TH−V_CC=100 mV，page 6）。

## 2. 复位输出（\overline{RESET}）

该器件产生复位信号，复位输出为 **\overline{RESET}** 引脚（Pin 1）。

| 参数 | 值 | 页码 |
|---|---|---|
| V_OH（输出高电平，推挽） | ≥ **0.8 × V_CC**（V）条件：V_CC≥1.8 V, I_SOURCE=200 μA | page 6（V_OH） |
| V_OL（输出低电平，推挽） | ≤ **0.3**（V）条件：V_CC≥1 V, I_SINK=50 μA | page 6（V_OL） |
| 复位输出脉冲宽度 | **Reset Timeout Period（t_RP）= 140 ms（Min）/ 200 ms（Typ）/ 280 ms（Max）**；Description 描述典型 200 ms | page 6（t_RP）、page 1（Description） |
| 输出上升/下降时间（tr、tf） | **手册未提供** | — |
| 输出驱动能力 | 见下方额定参数 | — |

**复位输出特性细节：**
- **极性**：\overline{RESET} 为**低电平有效**（active-low）push-pull 输出（page 11, Reset Output；page 4 Pin Functions）。复位信号在 V_CC 低至 1 V 时仍保证输出逻辑低。
- **输出驱动强度**：手册提供的是 **\overline{RESET} 输出电流绝对最大额定值为 20 mA**（page 5, Absolute Maximum Ratings, Output Current \overline{RESET} Max 20 mA）。手册未直接给出推挽输出连续灌/拉电流的最大驱动规格，仅在 V_OH/V_OL 条件下给出 I_SINK=50 μA、I_SOURCE=200 μA 的测试负载。

## 说明（未查到项）

手册中对以下参数**未标注明确数值**：
- MR 输入的**上升/下降时间（tr、tf）**要求 —— 手册未给出；
- 复位**输出的上升/下降时间（tr、tf）**参数 —— 手册未给出；
- 明确的**输出连续驱动能力（灌/拉电流最大值）**规格 —— 手册仅在绝对最大额定值中给出 \overline{RESET} 输出电流最大 20 mA（page 5），并在 V_OH/V_OL 条件下给出测试负载值。

所有上述数值均严格取自手册原文（page 5、6、4、11 相关章节）。

pass：候选答案与参考答案在所有关键参数上一致：MR 输入阈值、最小脉冲宽度、内部上拉典型值、复位输出电平和时序均正确，极性（低电平有效）和手册未规定 tr/tf 也准确标注。附加提及 65 kΩ vs 50 kΩ 的差异虽不必要但不影响正确性。

### B

TPV6823C 为「低压监控电路」（Low-Voltage Supervisory Circuit with Watchdog and Manual Reset），其功能是产生复位信号，因此 RESET 为输出引脚，器件本身不接收外部复位输入；但器件提供 MR（手动复位）输入与 WDI（看门狗）输入。
复位输出极性：RESET 为主动低电平推挽输出（Active-Low Push-Pull），低电平有效。手册注明「Guaranteed Reset Output valid to Vcc=1V」。
复位输出 V_OL：条件 V_CC≥1V、I_sink=50μA 时，输出低电平最大 0.3V。
复位输出 V_OH：条件 V_CC≥1.8V、I_source=200μA 时，输出高电平下限为 0.8×V_CO。
复位输出脉冲宽度（复位超时周期 t_RP）：Min=140ms、Typ=200ms、Max=280ms。
复位输出驱动能力：RESET 引脚绝对最大输出电流额定值为 20mA；典型电气条件分别为 50μA 灌电流（V_OL）与 200μA 拉电流（V_OH）。
复位输出上升/下降时间（tr、tf）：器件手册中未给出 RESET 输出的上升/下降时间参数。
手动复位输入 MR（相当于复位触发输入）：V_ZW master手册，为方便说明整理如下——V_IL_MR≤0.3×V_CO，V_IH_MR≥0.7×V_CO，最小输入脉冲宽度 t_PW_MR 为 1μs（工艺），MR 低电平有效。
MR 脉冲尖峰抑制（MR Glitch Rejection）：Typ 100ns；MR 到复位输出的延迟 t_d_MR：Typ 1μs、Max 6μs。
MR 引脚内部上拉电阻：电气特性表中 R_PU_MR 为 Typ 50kΩ；引脚功能描述中标注为内部上拉 65-kΩ。两处数值存在不一致。
手册未提供标准的上升/下降时间（tr、tf）规格参数，包括复位输出与 MR 输入的上升/下降沿要求均未给出。
该器件（TPV6823C）是一颗产生复位信号的监控电路，RESET 为复位输出引脚。针对复位输出：1）极性为「低电平有效」的推挽输出（Active-Low Push-Pull）；2）输出高电平 V_OH 下限为 0.8×V_CO（条件 V_CC≥1.8V、I_source=200μA），输出低电平 V_OL 上限为 0.3V（条件 V_CC≥1V、I_sink=50μA）；3）复位输出脉冲宽度（复位超时周期 t_RP）为 140ms～280ms（典型 200ms）；4）RESET 输出上升/下降时间（tr、tf）在手册中「未给出」（无法确定）；5）输出驱动能力：RESET 引脚绝对最大输出电流额定值应为 20mA（手册标注 Output Current RESET 20mA），标准输出条件为 50μA 灌电流（V_OL）与 200μA 拉电流（V_OH）；6）手册未明确给出复位信号的上升/下降沿时间要求。关于『复位输入』：该器件不接收外部复位输入；其手动复位输入（MR）可视为复位触发输入——输入低电平阈值 V_IL_MR 为 0.3×V_CO（max），输入高电平阈值 V_IH_MR 为 0.7×V_CO（min），最小复位脉冲宽度(MR 输入)t_PW_MR 为 1μs（min），MR 为低电平有效；MR 内部上拉电阻在电气特性表中为 50kΩ（typ），而引脚功能描述为 65-kΩ，两处数据不一致，需以官方为准。复位输入（MR）的上升/下降时间要求（tr、tf）在手册中未给出（无法确定）。

pass：候选答案准确完整地覆盖了问题中要求的所有参数：MR输入阈值、最小脉冲宽度、内部上拉电阻，以及复位输出的VOH、VOL、脉冲宽度、极性等。还正确指出tr/tf在手册中未规定。额外提供的信息（如20mA最大输出电流、MR毛刺抑制100ns）不构成错误。MR上拉电阻50kΩ与65kΩ的不一致已被透明标注，关键值50kΩ与参考一致。判定为通过。

人工复核：双方通过状态不同的题目需复核；复核记录另存，保留原裁判结果。
