# 74AHC1G04; 74AHCT1G04

Inverter Rev. 07 — 31 May 2007

Product data sheet

## 1. General description

74AHC1G04 and 74AHCT1G04 are high-speed Si-gate CMOS devices. They provide an inverting buffer.

The AHC device has CMOS input switching levels and supply voltage range 2 V to 5.5 V.

The AHCT device has TTL input switching levels and supply voltage range 4.5 V to 5.5 V.

## 2. Features

■ Symmetrical output impedance

■ High noise immunity

■ Low power dissipation

■ Balanced propagation delays

■ SOT353-1 and SOT753 package options

■ ESD protection:

◆ HBM JESD22-A114E: exceeds 2000 V

◆ MM JESD22-A115-A: exceeds 200 V

◆ CDM JESD22-C101C: exceeds 1000 V

■ Specified from −40 °C to +125 °C

## 3. Ordering information

Table 1. Ordering information

<table><tr><td rowspan="2">Type number</td><td colspan="4">Package</td></tr><tr><td>Temperature range</td><td>Name</td><td>Description</td><td>Version</td></tr><tr><td>74AHC1G04GW</td><td>-40 °C to +125 °C</td><td>TSSOP5</td><td>plastic thin shrink small outline package; 5 leads; body width 1.25 mm</td><td>SOT353-1</td></tr><tr><td>74AHCT1G04GW</td><td></td><td></td><td></td><td></td></tr><tr><td>74AHC1G04GV</td><td>-40 °C to +125 °C</td><td>SC-74A</td><td>plastic surface-mounted package; 5 leads</td><td>SOT753</td></tr><tr><td>74AHCT1G04GV</td><td></td><td></td><td></td><td></td></tr></table>

Inverter

## 4. Marking

Table 2. Marking codes

<table><tr><td>Type number</td><td>Marking</td></tr><tr><td>74AHC1G04GW</td><td>AC</td></tr><tr><td>74AHC1G04GV</td><td>A04</td></tr><tr><td>74AHCT1G04GW</td><td>CC</td></tr><tr><td>74AHCT1G04GV</td><td>C04</td></tr></table>

## 5. Functional diagram

![](images/482bed713c873122cf1cf4be72ef1d760ac1679785305f8041f3283dfb09960c.jpg)  
Fig 1. Logic symbol

![](images/cf7f58a685e2948823eafa1ff3a09e048bb1fa30332b028faa475650d42db5e4.jpg)  
Fig 2. IEC logic symbol

![](images/0cffa3ff82758d04c658504b887779006c14e449616b819b009548f0b9d8ce37.jpg)  
Fig 3. Logic diagram

## 6. Pinning information

## 6.1 Pinning

![](images/d55f2478df96985404b082009a8561b53be7acc697b10c4de37e0314ed4c2326.jpg)  
Fig 4. Pin configuration

## 6.2 Pin description

Table 3. Pin description

<table><tr><td>Symbol</td><td>Pin</td><td>Description</td></tr><tr><td>n.c.</td><td>1</td><td>not connected</td></tr><tr><td>A</td><td>2</td><td>data input</td></tr><tr><td>GND</td><td>3</td><td>ground (0 V)</td></tr><tr><td>Y</td><td>4</td><td>data output</td></tr><tr><td> $V_{CC}$ </td><td>5</td><td>supply voltage</td></tr></table>

Inverter

## 7. Functional description

Table 4. Function table  
H = HIGH voltage level; L = LOW voltage level

<table><tr><td>Input</td><td>Output</td></tr><tr><td>A</td><td>Y</td></tr><tr><td>L</td><td>H</td></tr><tr><td>H</td><td>L</td></tr></table>

## 8. Limiting values

Table 5. Limiting values  
In accordance with the Absolute Maximum Rating System (IEC 60134)

<table><tr><td>Symbol</td><td>Parameter</td><td>Conditions</td><td>Min</td><td>Max</td><td>Unit</td></tr><tr><td> $V_{CC}$ </td><td>supply voltage</td><td></td><td>-0.5</td><td>+7.0</td><td>V</td></tr><tr><td> $V_I$ </td><td>input voltage</td><td></td><td>-0.5</td><td>+7.0</td><td>V</td></tr><tr><td> $I_{IK}$ </td><td>input clamping current</td><td> $V_I < -0.5 V$ </td><td>-20</td><td>-</td><td>mA</td></tr><tr><td> $I_{OK}$ </td><td>output clamping current</td><td> $V_O < -0.5 V$  or  $V_O > V_{CC} + 0.5 V$ </td><td>[1]</td><td>±20</td><td>mA</td></tr><tr><td> $I_O$ </td><td>output current</td><td> $-0.5 V < V_O < V_{CC} + 0.5 V$ </td><td>-</td><td>±25</td><td>mA</td></tr><tr><td> $I_{CC}$ </td><td>supply current</td><td></td><td>-</td><td>75</td><td>mA</td></tr><tr><td> $I_{GND}$ </td><td>ground current</td><td></td><td>-75</td><td>-</td><td>mA</td></tr><tr><td> $T_{stg}$ </td><td>storage temperature</td><td></td><td>-65</td><td>+150</td><td>°C</td></tr><tr><td> $P_{tot}$ </td><td>total power dissipation</td><td> $T_{amb} = -40 °C$  to +125 °C</td><td>[2]</td><td>250</td><td>mW</td></tr></table>

[1] The input and output voltage ratings may be exceeded if the input and output current ratings are observed.  
[2] For both TSSOP5 and SC-74A packages: above $8 7 . 5 ^ { \circ } \mathrm { C }$ the value of $\mathsf { P } _ { \mathsf { t o t } }$ derates linearly with 4.0 mW/K.

## 9. Recommended operating conditions

Table 6. Recommended operating conditions Voltages are referenced to GND (ground = 0 V).

<table><tr><td rowspan="2">Symbol</td><td rowspan="2">Parameter</td><td rowspan="2">Conditions</td><td colspan="3">74AHC1G04</td><td colspan="3">74AHCT1G04</td><td rowspan="2">Unit</td></tr><tr><td>Min</td><td>Typ</td><td>Max</td><td>Min</td><td>Typ</td><td>Max</td></tr><tr><td> $V_{CC}$ </td><td>supply voltage</td><td></td><td>2.0</td><td>5.0</td><td>5.5</td><td>4.5</td><td>5.0</td><td>5.5</td><td>V</td></tr><tr><td> $V_I$ </td><td>input voltage</td><td></td><td>0</td><td>-</td><td>5.5</td><td>0</td><td>-</td><td>5.5</td><td>V</td></tr><tr><td> $V_O$ </td><td>output voltage</td><td></td><td>0</td><td>-</td><td> $V_{CC}$ </td><td>0</td><td>-</td><td> $V_{CC}$ </td><td>V</td></tr><tr><td> $T_{amb}$ </td><td>ambient temperature</td><td></td><td>-40</td><td>+25</td><td>+125</td><td>-40</td><td>+25</td><td>+125</td><td>°C</td></tr><tr><td rowspan="2"> $\Delta t/\Delta V$ </td><td rowspan="2">input transition rise and fall rate</td><td> $V_{CC}=3.3 V \pm 0.3 V$ </td><td>-</td><td>-</td><td>100</td><td>-</td><td>-</td><td>-</td><td>ns/V</td></tr><tr><td> $V_{CC}=5.0 V \pm 0.5 V$ </td><td>-</td><td>-</td><td>20</td><td>-</td><td>-</td><td>20</td><td>ns/V</td></tr></table>

Inverter

## 10. Static characteristics

Table 7. Static characteristics Voltages are referenced to GND (ground = 0 V).

<table><tr><td rowspan="2">Symbol</td><td rowspan="2">Parameter</td><td rowspan="2">Conditions</td><td colspan="3">25 °C</td><td colspan="2">-40 °C to +85 °C</td><td colspan="2">-40 °C to +125 °C</td><td rowspan="2">Unit</td></tr><tr><td>Min</td><td>Typ</td><td>Max</td><td>Min</td><td>Max</td><td>Min</td><td>Max</td></tr><tr><td colspan="11">For type 74AHC1G04</td></tr><tr><td rowspan="3"> $V_{IH}$ </td><td rowspan="3">HIGH-level input voltage</td><td> $V_{CC}=2.0 V$ </td><td>1.5</td><td>-</td><td>-</td><td>1.5</td><td>-</td><td>1.5</td><td>-</td><td>V</td></tr><tr><td> $V_{CC}=3.0 V$ </td><td>2.1</td><td>-</td><td>-</td><td>2.1</td><td>-</td><td>2.1</td><td>-</td><td>V</td></tr><tr><td> $V_{CC}=5.5 V$ </td><td>3.85</td><td>-</td><td>-</td><td>3.85</td><td>-</td><td>3.85</td><td>-</td><td>V</td></tr><tr><td rowspan="3"> $V_{IL}$ </td><td rowspan="3">LOW-level input voltage</td><td> $V_{CC}=2.0 V$ </td><td>-</td><td>-</td><td>0.5</td><td>-</td><td>0.5</td><td>-</td><td>0.5</td><td>V</td></tr><tr><td> $V_{CC}=3.0 V$ </td><td>-</td><td>-</td><td>0.9</td><td>-</td><td>0.9</td><td>-</td><td>0.9</td><td>V</td></tr><tr><td> $V_{CC}=5.5 V$ </td><td>-</td><td>-</td><td>1.65</td><td>-</td><td>1.65</td><td>-</td><td>1.65</td><td>V</td></tr><tr><td rowspan="6"> $V_{OH}$ </td><td rowspan="6">HIGH-level output voltage</td><td> $V_I=V_{IH} or V_{IL}$ </td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td> $I_O=-50 μA; V_{CC}=2.0 V$ </td><td>1.9</td><td>2.0</td><td>-</td><td>1.9</td><td>-</td><td>1.9</td><td>-</td><td>V</td></tr><tr><td> $I_O=-50 μA; V_{CC}=3.0 V$ </td><td>2.9</td><td>3.0</td><td>-</td><td>2.9</td><td>-</td><td>2.9</td><td>-</td><td>V</td></tr><tr><td> $I_O=-50 μA; V_{CC}=4.5 V$ </td><td>4.4</td><td>4.5</td><td>-</td><td>4.4</td><td>-</td><td>4.4</td><td>-</td><td>V</td></tr><tr><td> $I_O=-4.0 mA; V_{CC}=3.0 V$ </td><td>2.58</td><td>-</td><td>-</td><td>2.48</td><td>-</td><td>2.40</td><td>-</td><td>V</td></tr><tr><td> $I_O=-8.0 mA; V_{CC}=4.5 V$ </td><td>3.94</td><td>-</td><td>-</td><td>3.8</td><td>-</td><td>3.70</td><td>-</td><td>V</td></tr><tr><td rowspan="6"> $V_{OL}$ </td><td rowspan="6">LOW-level output voltage</td><td> $V_I=V_{IH} or V_{IL}$ </td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td> $I_O=50 μA; V_{CC}=2.0 V$ </td><td>-</td><td>0</td><td>0.1</td><td>-</td><td>0.1</td><td>-</td><td>0.1</td><td>V</td></tr><tr><td> $I_O=50 μA; V_{CC}=3.0 V$ </td><td>-</td><td>0</td><td>0.1</td><td>-</td><td>0.1</td><td>-</td><td>0.1</td><td>V</td></tr><tr><td> $I_O=50 μA; V_{CC}=4.5 V$ </td><td>-</td><td>0</td><td>0.1</td><td>-</td><td>0.1</td><td>-</td><td>0.1</td><td>V</td></tr><tr><td> $I_O=4.0 mA; V_{CC}=3.0 V$ </td><td>-</td><td>-</td><td>0.36</td><td>-</td><td>0.44</td><td>-</td><td>0.55</td><td>V</td></tr><tr><td> $I_O=8.0 mA; V_{CC}=4.5 V$ </td><td>-</td><td>-</td><td>0.36</td><td>-</td><td>0.44</td><td>-</td><td>0.55</td><td>V</td></tr><tr><td> $I_I$ </td><td>input leakage current</td><td> $V_I=5.5 V or GND; V_{CC}=0 V to 5.5 V$ </td><td>-</td><td>-</td><td>0.1</td><td>-</td><td>1.0</td><td>-</td><td>2.0</td><td>μA</td></tr><tr><td> $I_{CC}$ </td><td>supply current</td><td> $V_I=V_{CC} or GND; I_O=0 A; V_{CC}=5.5 V$ </td><td>-</td><td>-</td><td>1.0</td><td>-</td><td>10</td><td>-</td><td>40</td><td>μA</td></tr><tr><td> $C_I$ </td><td>input capacitance</td><td></td><td>-</td><td>1.5</td><td>10</td><td>-</td><td>10</td><td>-</td><td>10</td><td>pF</td></tr><tr><td colspan="11">For type 74AHCT1G04</td></tr><tr><td> $V_{IH}$ </td><td>HIGH-level input voltage</td><td> $V_{CC}=4.5 V to 5.5 V$ </td><td>2.0</td><td>-</td><td>-</td><td>2.0</td><td>-</td><td>2.0</td><td>-</td><td>V</td></tr><tr><td> $V_{IL}$ </td><td>LOW-level input voltage</td><td> $V_{CC}=4.5 V to 5.5 V$ </td><td>-</td><td>-</td><td>0.8</td><td>-</td><td>0.8</td><td>-</td><td>0.8</td><td>V</td></tr><tr><td rowspan="3"> $V_{OH}$ </td><td rowspan="3">HIGH-level output voltage</td><td> $V_I=V_{IH} or V_{IL}; V_{CC}=4.5 V$ </td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td> $I_O=-50 μA$ </td><td>4.4</td><td>4.5</td><td>-</td><td>4.4</td><td>-</td><td>4.4</td><td>-</td><td>V</td></tr><tr><td> $I_O=-8.0 mA$ </td><td>3.94</td><td>-</td><td>-</td><td>3.8</td><td>-</td><td>3.70</td><td>-</td><td>V</td></tr><tr><td rowspan="3"> $V_{OL}$ </td><td rowspan="3">LOW-level output voltage</td><td> $V_I=V_{IH} or V_{IL}; V_{CC}=4.5 V$ </td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td> $I_O=50 μA$ </td><td>-</td><td>0</td><td>0.1</td><td>-</td><td>0.1</td><td>-</td><td>0.1</td><td>V</td></tr><tr><td> $I_O=8.0 mA$ </td><td>-</td><td>-</td><td>0.36</td><td>-</td><td>0.44</td><td>-</td><td>0.55</td><td>V</td></tr><tr><td> $I_I$ </td><td>input leakage current</td><td> $V_I=5.5 V or GND; V_{CC}=0 V to 5.5 V$ </td><td>-</td><td>-</td><td>0.1</td><td>-</td><td>1.0</td><td>-</td><td>2.0</td><td>μA</td></tr></table>

Table 7. Static characteristics  
Voltages are referenced to GND (ground = 0 V).

<table><tr><td rowspan="2">Symbol</td><td rowspan="2">Parameter</td><td rowspan="2">Conditions</td><td colspan="3">25 °C</td><td colspan="2">-40 °C to +85 °C</td><td colspan="2">-40 °C to +125 °C</td><td rowspan="2">Unit</td></tr><tr><td>Min</td><td>Typ</td><td>Max</td><td>Min</td><td>Max</td><td>Min</td><td>Max</td></tr><tr><td> $I_{CC}$ </td><td>supply current</td><td> $V_I = V_{CC}$  or GND;  $I_O = 0$  A; $V_{CC} = 5.5$  V</td><td>-</td><td>-</td><td>1.0</td><td>-</td><td>10</td><td>-</td><td>40</td><td>μA</td></tr><tr><td> $\Delta I_{CC}$ </td><td>additional supply current</td><td>per input pin;  $V_I = 3.4$  V;other inputs at  $V_{CC}$  or GND; $I_O = 0$  A;  $V_{CC} = 5.5$  V</td><td>-</td><td>-</td><td>1.35</td><td>-</td><td>1.5</td><td>-</td><td>1.5</td><td>mA</td></tr><tr><td> $C_I$ </td><td>input capacitance</td><td></td><td>-</td><td>1.5</td><td>10</td><td>-</td><td>10</td><td>-</td><td>10</td><td>pF</td></tr></table>

## 11. Dynamic characteristics

Table 8. Dynamic characteristics  
GND = 0 V; $t _ { r } = t _ { f } = \leq 3 . O$ ns. For test circuit see Figure 6

<table><tr><td rowspan="2">Symbol</td><td rowspan="2">Parameter</td><td rowspan="2" colspan="2">Conditions</td><td colspan="3">25 °C</td><td colspan="2">-40 °C to +85 °C</td><td colspan="2">-40 °C to +125 °C</td><td rowspan="2">Unit</td></tr><tr><td>Min</td><td>Typ</td><td>Max</td><td>Min</td><td>Max</td><td>Min</td><td>Max</td></tr><tr><td colspan="12">For type 74AHC1G04</td></tr><tr><td rowspan="7"> $t_{pd}$ </td><td rowspan="7">propagation delay</td><td>A to Y; see Figure 5</td><td>[1]</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td> $V_{CC}$ =3.0 V to 3.6 V</td><td>[2]</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td> $C_L$ =15 pF</td><td></td><td>-</td><td>4.3</td><td>7.1</td><td>1.0</td><td>8.5</td><td>1.0</td><td>11.0</td><td>ns</td></tr><tr><td> $C_L$ =50 pF</td><td></td><td>-</td><td>6.1</td><td>10.6</td><td>1.0</td><td>12</td><td>1.0</td><td>14.5</td><td>ns</td></tr><tr><td> $V_{CC}$ =4.5 V to 5.5 V</td><td>[3]</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td> $C_L$ =15 pF</td><td></td><td>-</td><td>3.1</td><td>5.5</td><td>1.0</td><td>6.5</td><td>1.0</td><td>7.0</td><td>ns</td></tr><tr><td> $C_L$ =50 pF</td><td></td><td>-</td><td>4.5</td><td>7.5</td><td>1.0</td><td>8.5</td><td>1.0</td><td>9.5</td><td>ns</td></tr><tr><td> $C_{PD}$ </td><td>power dissipation capacitance</td><td>per buffer; $C_L$ =50 pF; f=1 MHz; $V_I$ =GND to  $V_{CC}$ </td><td>[4]</td><td>-</td><td>15</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td><td>pF</td></tr><tr><td colspan="12">For type 74AHCT1G04</td></tr><tr><td rowspan="4"> $t_{pd}$ </td><td rowspan="4">propagation delay</td><td>A to Y; see Figure 5</td><td>[1]</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td> $V_{CC}$ =4.5 V to 5.5 V</td><td>[3]</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td> $C_L$ =15 pF</td><td></td><td>-</td><td>3.4</td><td>6.7</td><td>1.0</td><td>7.5</td><td>1.0</td><td>8.5</td><td>ns</td></tr><tr><td> $C_L$ =50 pF</td><td></td><td>-</td><td>4.9</td><td>7.7</td><td>1.0</td><td>8.5</td><td>1.0</td><td>10.0</td><td>ns</td></tr><tr><td> $C_{PD}$ </td><td>power dissipation capacitance</td><td>per buffer; $C_L$ =50 pF; f=1 MHz; $V_I$ =GND to  $V_{CC}$ </td><td>[4]</td><td>-</td><td>16</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td><td>pF</td></tr></table>

[1] $\mathrm { \Delta t _ { p d } }$ is the same as t<sub>PLH</sub> and t<sub>PHL</sub>.  
[2] Typical values are measured at $\mathsf { V } _ { \mathsf { C C } } = 3 . 3 \mathsf { V } .$  
[3] Typical values are measured at $\mathsf { V } _ { \mathsf { C C } } = 5 . 0 \mathsf { V } .$  
[4] $C _ { P D }$ is used to determine the dynamic power dissipation $\mathsf { P } _ { \mathsf { D } } \left( \mu \mathsf { W } \right)$  
$\mathsf { P } _ { \mathsf { D } } = \mathsf { C } _ { \mathsf { P D } } \times \mathsf { V } _ { \mathsf { C C } } { } ^ { 2 } \times \mathsf { f } _ { \mathsf { i } } + \sum \left( \mathsf { C } _ { \mathsf { L } } \times \mathsf { V } _ { \mathsf { C C } } { } ^ { 2 } \times \mathsf { f } _ { \mathsf { o } } \right)$ where:  
f<sub>i</sub> = input frequency in MHz; f<sub>o</sub> = output frequency in MHz;  
C<sub>L</sub> = output load capacitance in $\mathsf { p F } ;$  
V<sub>CC</sub> = supply voltage in Volts;  
N = total load switching outputs;  
Σ(C<sub>L</sub> × V<sub>CC</sub><sup>2</sup> × f<sub>o</sub>) = sum of outputs.

## 12. Waveforms

![](images/73d90ba787cefcc6020d6506d0c47865577c5ef88595ccc030fd338a636530a1.jpg)

Measurement points are given in Table 9.

Fig 5. Input (A) to output (Y) propagation delays  
Table 9. Measurement point

<table><tr><td rowspan="2">Type</td><td>Input</td><td>Input</td><td>Output</td></tr><tr><td> $V_I$ </td><td> $V_M$ </td><td> $V_M$ </td></tr><tr><td>74AHC1G04</td><td>GND to  $V_{CC}$ </td><td>0.5 ×  $V_{CC}$ </td><td>0.5 ×  $V_{CC}$ </td></tr><tr><td>74AHCT1G04</td><td>GND to 3.0 V</td><td>1.5 V</td><td>0.5 ×  $V_{CC}$ </td></tr></table>

![](images/2f9a571288405b227b7ee8ec91e0c08039982b4e1e166df79c051eda69f52365.jpg)

Test data is given in Table 8. Definitions for test circuit:

$\mathsf { C } _ { \mathsf { L } } = \mathsf { L }$ Load capacitance including jig and probe capacitance.

R<sub>T</sub> = Termination resistance should be equal to output impedance $Z _ { 0 }$ of the pulse generator.

Fig 6. Load circuitry for switching times

## 13. Package outline

TSSOP5: plastic thin shrink small outline package; 5 leads; body width 1.25 mm

SOT353-1

![](images/fcf10d8de10de1996b4406bddbe22f4fba4096f93a4398d514bb7bdd8851cec0.jpg)

![](images/9286a167df911498eec74e55c20141cb89fc53fbaa3d80ca2ca63eead0629cde.jpg)

![](images/9bca9e5fc0f89166e4520bd5923df7d4b31bacdbfbcad272d7e7e00aae9007db.jpg)

![](images/bdd3fe31d0132a4b7f2ad63ebebf1ade70d545ccee6f104d9d5b4b5f8d34749f.jpg)  
detail X

![](images/e0bd4649caa457bcb8c2ad152edef954733c0719a97b2046f8c8c9f81ab62a65.jpg)

DIMENSIONS (mm are the original dimensions)

<table><tr><td>UNIT</td><td>A max.</td><td>A1</td><td>A2</td><td>A3</td><td>bp</td><td>c</td><td>D(1)</td><td>E(1)</td><td>e</td><td>e1</td><td>HE</td><td>L</td><td>Lp</td><td>v</td><td>w</td><td>y</td><td>Z(1)</td><td>θ</td></tr><tr><td>mm</td><td>1.1</td><td>0.10</td><td>1.00.8</td><td>0.15</td><td>0.300.15</td><td>0.250.08</td><td>2.251.85</td><td>1.351.15</td><td>0.65</td><td>1.3</td><td>2.252.0</td><td>0.425</td><td>0.460.21</td><td>0.3</td><td>0.1</td><td>0.1</td><td>0.600.15</td><td>7°0°</td></tr></table>

Note

1. Plastic or metal protrusions of 0.15 mm maximum per side are not included.

<table><tr><td rowspan="2">OUTLINE VERSION</td><td colspan="4">REFERENCES</td><td rowspan="2">EUROPEAN PROJECTION</td><td rowspan="2">ISSUE DATE</td></tr><tr><td>IEC</td><td>JEDEC</td><td>JEITA</td><td></td></tr><tr><td>SOT353-1</td><td></td><td>MO-203</td><td>SC-88A</td><td></td><td></td><td>-00-09-0103-02-19</td></tr></table>

Fig 7. Package outline SOT353-1 (TSSOP5)

![](images/709cfe8af40f1426bad7974d7f32f4d6e7d2fcf860598b07c6e8650abf22ca92.jpg)

Plastic surface-mounted package; 5 leads  
SOT753  
DIMENSIONS (mm are the original dimensions)

<table><tr><td>UNIT</td><td>A</td><td> $A_1$ </td><td>bp</td><td>c</td><td>D</td><td>E</td><td>e</td><td> $H_E$ </td><td> $L_p$ </td><td>Q</td><td>v</td><td>w</td><td>y</td></tr><tr><td rowspan="2">mm</td><td>1.1</td><td>0.100</td><td>0.40</td><td>0.26</td><td>3.1</td><td>1.7</td><td rowspan="2">0.95</td><td>3.0</td><td>0.6</td><td>0.33</td><td rowspan="2">0.2</td><td rowspan="2">0.2</td><td rowspan="2">0.1</td></tr><tr><td>0.9</td><td>0.013</td><td>0.25</td><td>0.10</td><td>2.7</td><td>1.3</td><td>2.5</td><td>0.2</td><td>0.23</td></tr></table>

<table><tr><td rowspan="2">OUTLINE VERSION</td><td colspan="4">REFERENCES</td><td rowspan="2">EUROPEAN PROJECTION</td><td rowspan="2">ISSUE DATE</td></tr><tr><td>IEC</td><td>JEDEC</td><td>JEITA</td><td></td></tr><tr><td>SOT753</td><td></td><td></td><td>SC-74A</td><td></td><td></td><td>-02-04-1606-03-16</td></tr></table>

Fig 8. Package outline SOT753 (SC-74A)

Inverter

## 14. Abbreviations

Table 10. Abbreviations

<table><tr><td>Acronym</td><td>Description</td></tr><tr><td>CDM</td><td>Charged Device Model</td></tr><tr><td>DUT</td><td>Device Under Test</td></tr><tr><td>ESD</td><td>ElectroStatic Discharge</td></tr><tr><td>HBM</td><td>Human Body Model</td></tr><tr><td>MM</td><td>Machine Model</td></tr><tr><td>TTL</td><td>Transistor-Transistor Logic</td></tr></table>

## 15. Revision history

Table 11. Revision history

<table><tr><td>Document ID</td><td>Release date</td><td>Data sheet status</td><td>Change notice</td><td>Supersedes</td></tr><tr><td>74AHC_AHCT1G04_7</td><td>20070531</td><td>Product data sheet</td><td>-</td><td>74AHC_AHCT1G04_6</td></tr></table>

Modifications: • The format of this data sheet has been redesigned to comply with the new identity guidelines of NXP Semiconductors.

• Legal texts have been adapted to the new company name where appropriate.

• Package SOT353 changed to SOT353-1 in Section 3 and Section 13

• Quick reference data and Soldering sections removed.

<table><tr><td>74AHC_AHCT1G04_6</td><td>20030904</td><td>Product specification</td><td>-</td><td>74AHC_AHCT1G04_5</td></tr><tr><td>74AHC_AHCT1G04_5</td><td>20020527</td><td>Product specification</td><td>-</td><td>74AHC_AHCT1G04_4</td></tr><tr><td>74AHC_AHCT1G04_4</td><td>20020215</td><td>Product specification</td><td>-</td><td>74AHC_AHCT1G04_3</td></tr><tr><td>74AHC_AHCT1G04_3</td><td>20010131</td><td>Product specification</td><td>-</td><td>74AHC_AHCT1G04_2</td></tr><tr><td>74AHC_AHCT1G04_2</td><td>19990127</td><td>Product specification</td><td>-</td><td>74AHC_AHCT1G04_1</td></tr><tr><td>74AHC_AHCT1G04_N_1</td><td>19981125</td><td>Preliminary specification</td><td>-</td><td>-</td></tr></table>

Inverter

## 16. Legal information

## 16.1 Data sheet status

<table><tr><td>Document status[1][2]</td><td>Product status[3]</td><td>Definition</td></tr><tr><td>Objective [short] data sheet</td><td>Development</td><td>This document contains data from the objective specification for product development.</td></tr><tr><td>Preliminary [short] data sheet</td><td>Qualification</td><td>This document contains data from the preliminary specification.</td></tr><tr><td>Product [short] data sheet</td><td>Production</td><td>This document contains the product specification.</td></tr></table>

[1] Please consult the most recently issued document before initiating or completing a design.  
[2] The term ‘short data sheet’ is explained in section “Definitions”.  
[3] The product status of device(s) described in this document may have changed since this document was published and may differ in case of multiple devices. The latest product status information is available on the Internet at URL http://www.nxp.com.

## 16.2 Definitions

Draft — The document is a draft version only. The content is still under internal review and subject to formal approval, which may result in modifications or additions. NXP Semiconductors does not give any representations or warranties as to the accuracy or completeness of information included herein and shall have no liability for the consequences of use of such information.

Short data sheet — A short data sheet is an extract from a full data sheet with the same product type number(s) and title. A short data sheet is intended for quick reference only and should not be relied upon to contain detailed and full information. For detailed and full information see the relevant full data sheet, which is available on request via the local NXP Semiconductors sales office. In case of any inconsistency or conflict with the short data sheet, the full data sheet shall prevail.

## 16.3 Disclaimers

General — Information in this document is believed to be accurate and reliable. However, NXP Semiconductors does not give any representations or warranties, expressed or implied, as to the accuracy or completeness of such information and shall have no liability for the consequences of use of such information.

Right to make changes — NXP Semiconductors reserves the right to make changes to information published in this document, including without limitation specifications and product descriptions, at any time and without notice. This document supersedes and replaces all information supplied prior to the publication hereof.

Suitability for use — NXP Semiconductors products are not designed, authorized or warranted to be suitable for use in medical, military, aircraft, space or life support equipment, nor in applications where failure or

malfunction of a NXP Semiconductors product can reasonably be expected to result in personal injury, death or severe property or environmental damage. NXP Semiconductors accepts no liability for inclusion and/or use of NXP Semiconductors products in such equipment or applications and therefore such inclusion and/or use is at the customer’s own risk.

Applications — Applications that are described herein for any of these products are for illustrative purposes only. NXP Semiconductors makes no representation or warranty that such applications will be suitable for the specified use without further testing or modification.

Limiting values — Stress above one or more limiting values (as defined in the Absolute Maximum Ratings System of IEC 60134) may cause permanent damage to the device. Limiting values are stress ratings only and operation of the device at these or any other conditions above those given in the Characteristics sections of this document is not implied. Exposure to limiting values for extended periods may affect device reliability.

Terms and conditions of sale — NXP Semiconductors products are sold subject to the general terms and conditions of commercial sale, as published at http://www.nxp.com/profile/terms, including those pertaining to warranty, intellectual property rights infringement and limitation of liability, unless explicitly otherwise agreed to in writing by NXP Semiconductors. In case of any inconsistency or conflict between information in this document and such terms and conditions, the latter will prevail.

No offer to sell or license — Nothing in this document may be interpreted or construed as an offer to sell products that is open for acceptance or the grant, conveyance or implication of any license under any copyrights, patents or other industrial or intellectual property rights.

## 16.4 Trademarks

Notice: All referenced brands, product names, service names and trademarks are the property of their respective owners.

## 17. Contact information

For additional information, please visit: http://www.nxp.com

For sales office addresses, send an email to: salesaddresses@nxp.com

## 18. Contents

General description....1  
Features....1  
Ordering information....1  
Marking....2  
Functional diagram....2  
Pinning information....2  
6.1 Pinning....2  
6.2 Pin description....2  
Functional description....3  
8 Limiting values....3  
9 Recommended operating conditions....3  
10 Static characteristics....4  
11 Dynamic characteristics....5  
12 Waveforms....6  
13 Package outline....7  
14 Abbreviations....9  
15 Revision history....9  
16 Legal information....10  
16.1 Data sheet status....10  
16.2 Definitions....10  
16.3 Disclaimers....10  
16.4 Trademarks....10  
17 Contact information....10  
18 Contents....11

Please be aware that important notices concerning this document and the product(s) described herein, have been included in section ‘Legal information’.