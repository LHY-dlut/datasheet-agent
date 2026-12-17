"""Built-in device parameter profiles and parameter dictionary registry."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence

from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.extraction.models import (
    ParameterDimension,
    ParameterProfile,
    ParameterSpec,
    SectionDomain,
)

DEFAULT_SCHEMA_VERSION = "1.0.0"

_COMMON_SPECS: dict[str, ParameterSpec] = {
    "supply_voltage_operating": ParameterSpec(
        key="supply_voltage_operating",
        display_name="推荐工作供电电压 (Operating Supply Voltage)",
        symbols=["VIN", "VCC", "VDD", "VS"],
        aliases=[
            "Operating supply voltage",
            "Recommended operating supply voltage",
            "Input voltage range",
            "Supply voltage range",
            "工作电压",
            "输入电压范围",
        ],
        allowed_domains=[
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
        ],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["min", "typ", "max"],
        key_conditions=["TA", "TJ"],
        description="器件正常工作的推荐电源或输入电压范围，不可与绝对最大额定值混淆。",
    ),
    "vin_abs_max": ParameterSpec(
        key="vin_abs_max",
        display_name="输入/供电绝对最大额定电压 (Absolute Maximum Supply Voltage)",
        symbols=["VIN_MAX", "VCC_MAX", "VDD_MAX", "VIN", "VCC", "VDD"],
        aliases=[
            "Absolute maximum input voltage",
            "Supply voltage absolute maximum",
            "最大额定供电电压",
            "极限输入电压",
        ],
        allowed_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        excluded_domains=[
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
        ],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["min", "max"],
        key_conditions=["TA", "TJ"],
        description="绝对最大额定值表中的供电或输入电压极限。",
    ),
    "output_voltage": ParameterSpec(
        key="output_voltage",
        display_name="输出电压 (Output Voltage)",
        symbols=["VOUT", "VO"],
        aliases=["Output voltage", "Regulated output voltage", "输出电压"],
        allowed_domains=[
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
        ],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["min", "typ", "max", "nominal"],
        key_conditions=["VIN", "IOUT", "TA"],
        description="稳压器或电源器件的正常工作输出电压范围或标称值。",
    ),
    "dropout_voltage": ParameterSpec(
        key="dropout_voltage",
        display_name="压差 (Dropout Voltage)",
        symbols=["VDO", "VDROP", "V_DO"],
        aliases=["Dropout voltage", "Drop-out voltage", "低压差", "压降"],
        allowed_domains=[SectionDomain.ELECTRICAL_CHARACTERISTICS],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["typ", "max"],
        key_conditions=["IOUT", "VOUT", "TA", "TJ"],
        description="LDO 在指定输出电流和输出电压条件下的最小输入输出压差。",
    ),
    "quiescent_current": ParameterSpec(
        key="quiescent_current",
        display_name="静态电流 (Quiescent Current)",
        symbols=["IQ", "IGND", "ICC", "IDD"],
        aliases=["Quiescent current", "Ground pin current", "Supply current", "静态电流"],
        allowed_domains=[SectionDomain.ELECTRICAL_CHARACTERISTICS],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.CURRENT,
        canonical_unit="A",
        expected_qualifiers=["typ", "max"],
        key_conditions=["VIN", "IOUT", "TA", "mode"],
        description="无载或指定轻载条件下的器件静态/地电流。",
    ),
    "output_current_max": ParameterSpec(
        key="output_current_max",
        display_name="最大输出电流 (Maximum Output Current)",
        symbols=["IOUT", "IO", "IL"],
        aliases=[
            "Output current",
            "Maximum output current",
            "Continuous output current",
            "最大输出电流",
        ],
        allowed_domains=[
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
        ],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.CURRENT,
        canonical_unit="A",
        expected_qualifiers=["min", "max", "nominal"],
        key_conditions=["VIN", "VOUT", "TA", "TJ"],
        description="推荐正常工作条件下的最大持续输出电流。",
    ),
    "min_output_capacitor": ParameterSpec(
        key="min_output_capacitor",
        display_name="最小输出电容要求 (Minimum Output Capacitor)",
        symbols=["COUT", "C_OUT", "CO"],
        aliases=[
            "Output capacitor",
            "Minimum output capacitance",
            "Output capacitance for stability",
            "最小输出电容",
            "输出电容",
        ],
        allowed_domains=[
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.PIN_FUNCTIONS,
        ],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.CAPACITANCE,
        canonical_unit="F",
        expected_qualifiers=["min", "nominal", "max"],
        key_conditions=["ESR", "effective_vs_nominal", "capacitor_type"],
        description="保证环路稳定所需的最小输出电容值（注意区分标称容值与有效容值）。",
    ),
    "min_input_capacitor": ParameterSpec(
        key="min_input_capacitor",
        display_name="最小输入电容要求 (Minimum Input Capacitor)",
        symbols=["CIN", "C_IN"],
        aliases=["Input capacitor", "Minimum input capacitance", "最小输入电容", "输入电容"],
        allowed_domains=[
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.PIN_FUNCTIONS,
        ],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.CAPACITANCE,
        canonical_unit="F",
        expected_qualifiers=["min", "nominal"],
        key_conditions=["capacitor_type"],
        description="输入端推荐最小去耦电容。",
    ),
    "voh": ParameterSpec(
        key="voh",
        display_name="高电平输出电压 (High-Level Output Voltage)",
        symbols=["VOH", "V_OH"],
        aliases=["High-level output voltage", "Output high voltage", "高电平输出电压"],
        allowed_domains=[SectionDomain.ELECTRICAL_CHARACTERISTICS],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["min", "typ"],
        key_conditions=["VCC", "VDD", "IOH", "TA"],
        description="数字/接口引脚的高电平输出电压，常见相对表达式如 VCC - 0.1 V。",
    ),
    "vol": ParameterSpec(
        key="vol",
        display_name="低电平输出电压 (Low-Level Output Voltage)",
        symbols=["VOL", "V_OL"],
        aliases=["Low-level output voltage", "Output low voltage", "低电平输出电压"],
        allowed_domains=[SectionDomain.ELECTRICAL_CHARACTERISTICS],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["typ", "max"],
        key_conditions=["VCC", "VDD", "IOL", "TA"],
        description="数字/接口引脚的低电平输出电压。",
    ),
    "vih": ParameterSpec(
        key="vih",
        display_name="高电平输入阈值电压 (High-Level Input Voltage)",
        symbols=["VIH", "V_IH"],
        aliases=[
            "High-level input voltage",
            "Input high voltage",
            "Positive-going input threshold",
            "高电平输入电压",
        ],
        allowed_domains=[
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
        ],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["min", "max"],
        key_conditions=["VCC", "VDD", "TA"],
        description="逻辑高电平输入最小阈值，可能为相对电源比例（如 0.7 * VCC）。",
    ),
    "vil": ParameterSpec(
        key="vil",
        display_name="低电平输入阈值电压 (Low-Level Input Voltage)",
        symbols=["VIL", "V_IL"],
        aliases=[
            "Low-level input voltage",
            "Input low voltage",
            "Negative-going input threshold",
            "低电平输入电压",
        ],
        allowed_domains=[
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
        ],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["min", "max"],
        key_conditions=["VCC", "VDD", "TA"],
        description="逻辑低电平输入最大阈值。",
    ),
    "propagation_delay": ParameterSpec(
        key="propagation_delay",
        display_name="传输延迟 (Propagation Delay)",
        symbols=["tpd", "tPLH", "tPHL"],
        aliases=["Propagation delay", "Propagation delay time", "传输延迟"],
        allowed_domains=[
            SectionDomain.SWITCHING_TIMING,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
        ],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.TIME,
        canonical_unit="s",
        expected_qualifiers=["min", "typ", "max"],
        key_conditions=["VCC", "CL", "RL", "TA"],
        description="信号从输入到输出的传输延迟时间。",
    ),
    "vds_max": ParameterSpec(
        key="vds_max",
        display_name="漏源耐压 (Drain-Source Breakdown / Max Voltage)",
        symbols=["VDSS", "VDS", "V(BR)DSS", "BVDSS"],
        aliases=["Drain-to-source voltage", "Drain-source breakdown voltage", "漏源击穿电压"],
        allowed_domains=[
            SectionDomain.ABSOLUTE_MAX_RATINGS,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
        ],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["min", "max"],
        key_conditions=["VGS", "ID", "TJ"],
        description="MOSFET 漏源最大耐压或击穿电压。",
    ),
    "vgs_max": ParameterSpec(
        key="vgs_max",
        display_name="栅源最大电压 (Gate-Source Max Voltage)",
        symbols=["VGSS", "VGS"],
        aliases=["Gate-to-source voltage", "Gate-source voltage maximum", "栅源最大电压"],
        allowed_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["min", "max"],
        key_conditions=["TJ"],
        description="MOSFET 绝对最大栅源电压。",
    ),
    "vgs_th": ParameterSpec(
        key="vgs_th",
        display_name="栅源阈值电压 (Gate-Source Threshold Voltage)",
        symbols=["VGS(th)", "VTH", "VGS_TH"],
        aliases=[
            "Gate threshold voltage",
            "Gate-source threshold voltage",
            "栅源阈值电压",
            "开启电压",
        ],
        allowed_domains=[SectionDomain.ELECTRICAL_CHARACTERISTICS],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["min", "typ", "max"],
        key_conditions=["VDS", "ID", "TJ", "TA"],
        description="MOSFET 栅源开启阈值电压。",
    ),
    "rds_on": ParameterSpec(
        key="rds_on",
        display_name="导通电阻 (Drain-Source On-Resistance)",
        symbols=["RDS(on)", "RDS_ON", "Rds(on)"],
        aliases=[
            "Static drain-source on-resistance",
            "Drain-source on-state resistance",
            "导通电阻",
        ],
        allowed_domains=[SectionDomain.ELECTRICAL_CHARACTERISTICS],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.RESISTANCE,
        canonical_unit="Ohm",
        expected_qualifiers=["typ", "max"],
        key_conditions=["VGS", "ID", "TJ", "TA"],
        description="MOSFET 在指定 VGS 和 ID 下的漏源导通电阻。",
    ),
    "id_continuous": ParameterSpec(
        key="id_continuous",
        display_name="持续漏极电流 (Continuous Drain Current)",
        symbols=["ID", "I_D"],
        aliases=["Continuous drain current", "Drain current", "持续漏极电流"],
        allowed_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.CURRENT,
        canonical_unit="A",
        expected_qualifiers=["max"],
        key_conditions=["TC", "TA", "VGS"],
        description="MOSFET 允许的持续漏极电流。",
    ),
    "qg_total": ParameterSpec(
        key="qg_total",
        display_name="总栅极电荷 (Total Gate Charge)",
        symbols=["Qg", "Q_g", "QG"],
        aliases=["Total gate charge", "总栅极电荷"],
        allowed_domains=[
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.SWITCHING_TIMING,
        ],
        excluded_domains=[SectionDomain.ABSOLUTE_MAX_RATINGS],
        dimension=ParameterDimension.CHARGE,
        canonical_unit="C",
        expected_qualifiers=["typ", "max"],
        key_conditions=["VDS", "VGS", "ID"],
        description="MOSFET 总栅极电荷。",
    ),
    "nominal_frequency": ParameterSpec(
        key="nominal_frequency",
        display_name="标称频率 (Nominal Frequency)",
        symbols=["F0", "f0", "fNOM"],
        aliases=["Nominal frequency", "Frequency", "标称频率", "中心频率"],
        allowed_domains=[
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.FREQUENCY,
        canonical_unit="Hz",
        expected_qualifiers=["nominal", "min", "max"],
        key_conditions=["CL", "TA"],
        description="晶振或时钟器件的标称工作频率。",
    ),
    "load_capacitance": ParameterSpec(
        key="load_capacitance",
        display_name="标称负载电容 (Load Capacitance)",
        symbols=["CL", "C_L"],
        aliases=["Load capacitance", "标称负载电容", "负载电容"],
        allowed_domains=[
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.CAPACITANCE,
        canonical_unit="F",
        expected_qualifiers=["nominal", "min", "max"],
        key_conditions=[],
        description="晶振指定的标称负载电容。",
    ),
    "esr_max": ParameterSpec(
        key="esr_max",
        display_name="最大等效串联电阻 (Equivalent Series Resistance)",
        symbols=["ESR", "RR", "R1"],
        aliases=["Equivalent series resistance", "Series resistance", "等效串联电阻", "谐振电阻"],
        allowed_domains=[
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.RESISTANCE,
        canonical_unit="Ohm",
        expected_qualifiers=["max", "typ"],
        key_conditions=["F0", "TA"],
        description="晶振最大等效串联电阻。",
    ),
    "shunt_capacitance": ParameterSpec(
        key="shunt_capacitance",
        display_name="等效并联电容 (Shunt Capacitance)",
        symbols=["C0", "C_0"],
        aliases=["Shunt capacitance", "Static capacitance", "静态电容", "等效并联电容"],
        allowed_domains=[
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.CAPACITANCE,
        canonical_unit="F",
        expected_qualifiers=["max", "typ"],
        key_conditions=[],
        description="晶振等效并联/静态电容 C0。",
    ),
    "crystal_type": ParameterSpec(
        key="crystal_type",
        display_name="晶体谐振类型 (Resonance Type)",
        symbols=[],
        aliases=["Resonance mode", "Parallel / Series", "晶体类型", "并联谐振", "串联谐振"],
        allowed_domains=[
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.ENUM,
        canonical_unit=None,
        expected_qualifiers=["nominal"],
        key_conditions=[],
        description="并联谐振 (Parallel) 或串联谐振 (Series)。",
    ),
    "oscillation_mode": ParameterSpec(
        key="oscillation_mode",
        display_name="振荡模式 (Oscillation Mode)",
        symbols=[],
        aliases=["Mode of oscillation", "Fundamental", "Overtone", "振荡模式", "基频", "泛音"],
        allowed_domains=[
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.ENUM,
        canonical_unit=None,
        expected_qualifiers=["nominal"],
        key_conditions=["F0"],
        description="基频 (Fundamental) 或泛音 (3rd Overtone 等)。",
    ),
    "rated_current": ParameterSpec(
        key="rated_current",
        display_name="额定电流 (Rated Current)",
        symbols=["IN", "IR", "I_RATED"],
        aliases=["Rated current", "Current rating", "Ampere rating", "额定电流"],
        allowed_domains=[
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.CURRENT,
        canonical_unit="A",
        expected_qualifiers=["nominal", "min", "max"],
        key_conditions=["part_number", "TA"],
        description="保险丝或保护器件的额定电流（排除安规认证栏中的机构认证电流）。",
    ),
    "rated_voltage": ParameterSpec(
        key="rated_voltage",
        display_name="额定电压 (Rated Voltage)",
        symbols=["VN", "VR", "V_RATED"],
        aliases=["Rated voltage", "Voltage rating", "额定电压"],
        allowed_domains=[
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.VOLTAGE,
        canonical_unit="V",
        expected_qualifiers=["nominal", "max"],
        key_conditions=["AC_or_DC"],
        description="保险丝或被动保护器件的额定工作电压。",
    ),
    "body_material": ParameterSpec(
        key="body_material",
        display_name="封装/主体材质 (Body Material)",
        symbols=[],
        aliases=["Material", "Body material", "Ceramic", "材质", "陶瓷", "玻璃", "电子"],
        allowed_domains=[
            SectionDomain.PACKAGE_ORDERING,
            SectionDomain.APPLICATION_NOTES,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.TEXT,
        canonical_unit=None,
        expected_qualifiers=["nominal"],
        key_conditions=[],
        description="器件主体或管体材质信息（如陶瓷、玻璃、聚合物等）。",
    ),
    "operating_temperature": ParameterSpec(
        key="operating_temperature",
        display_name="工作温度范围 (Operating Temperature Range)",
        symbols=["TA", "TJ", "TOPR", "Top"],
        aliases=[
            "Operating ambient temperature",
            "Operating junction temperature",
            "Operating temperature range",
            "工作温度",
            "工作环境温度",
            "工作结温",
        ],
        allowed_domains=[
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.ELECTRICAL_CHARACTERISTICS,
            SectionDomain.THERMAL_CHARACTERISTICS,
            SectionDomain.ABSOLUTE_MAX_RATINGS,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.TEMPERATURE,
        canonical_unit="C",
        expected_qualifiers=["min", "max"],
        key_conditions=["ambient_or_junction"],
        description=(
            "器件正常工作环境温度 TA 或工作结温 TJ 范围（不含单纯的存储温度 Tstg；"
            "优先取推荐工作条件表，分立器件如 MOSFET 可取极限表中的工作结温 TJ）。"
        ),
    ),
    "package_type": ParameterSpec(
        key="package_type",
        display_name="封装类型 (Package Type)",
        symbols=[],
        aliases=[
            "Package",
            "Package type",
            "Package name",
            "Package outline",
            "封装",
            "封装类型",
            "封装形式",
        ],
        allowed_domains=[
            SectionDomain.PACKAGE_ORDERING,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.TEXT,
        canonical_unit=None,
        expected_qualifiers=["nominal"],
        key_conditions=["part_number"],
        description="器件的封装名称或封装代码（如 VQFN-20、LGA 4x6、FCBGA676、BGA484 等）。",
    ),
    "package_length": ParameterSpec(
        key="package_length",
        display_name="封装长度 (Package Length)",
        symbols=[],
        aliases=[
            "Package length",
            "Body length",
            "Outline length",
            "Body size",
            "Part size",
            "Package dimensions",
            "Outline dimensions",
            "Dimensions",
            "封装长度",
            "外形长度",
            "器件长度",
        ],
        allowed_domains=[
            SectionDomain.PACKAGE_ORDERING,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.LENGTH,
        canonical_unit="mm",
        expected_qualifiers=["min", "typ", "max", "nominal"],
        key_conditions=["package"],
        description=(
            "封装本体外形长度（机械尺寸表中常对应 D 或 L，首页概览表常写作 Body size / Part size，"
            "单位通常为 mm；优先提取主本体尺寸而非引脚跨距或焊盘尺寸）。"
        ),
    ),
    "package_width": ParameterSpec(
        key="package_width",
        display_name="封装宽度 (Package Width)",
        symbols=[],
        aliases=[
            "Package width",
            "Body width",
            "Outline width",
            "Body size",
            "Part size",
            "Package dimensions",
            "Outline dimensions",
            "Dimensions",
            "封装宽度",
            "外形宽度",
            "器件宽度",
        ],
        allowed_domains=[
            SectionDomain.PACKAGE_ORDERING,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.LENGTH,
        canonical_unit="mm",
        expected_qualifiers=["min", "typ", "max", "nominal"],
        key_conditions=["package"],
        description=(
            "封装本体外形宽度（机械尺寸表中常对应 E 或 W，首页概览表常写作 Body size / Part size，"
            "单位通常为 mm；优先提取主本体尺寸而非引脚跨距或焊盘尺寸）。"
        ),
    ),
    "package_height": ParameterSpec(
        key="package_height",
        display_name="封装高度 (Package Height)",
        symbols=[],
        aliases=[
            "Package height",
            "Max height",
            "Total height",
            "Overall height",
            "Seated height",
            "Package thickness",
            "Body size",
            "Part size",
            "封装高度",
            "外形高度",
            "器件高度",
        ],
        allowed_domains=[
            SectionDomain.PACKAGE_ORDERING,
            SectionDomain.OTHER,
        ],
        dimension=ParameterDimension.LENGTH,
        canonical_unit="mm",
        expected_qualifiers=["min", "typ", "max", "nominal"],
        key_conditions=["package"],
        description=(
            "封装总高度/厚度（机械尺寸表中常对应 A 或图标题中的 max height，单位通常为 mm；"
            "注意区分总高 A 与离板高度 A1、塑封体厚度 A2）。"
        ),
    ),
    "package_height_tolerance": ParameterSpec(
        key="package_height_tolerance",
        display_name="封装高度公差 (Package Height Tolerance)",
        symbols=[],
        aliases=[
            "Height tolerance",
            "Package height tolerance",
            "高度公差",
            "封装高度公差",
        ],
        allowed_domains=[SectionDomain.PACKAGE_ORDERING],
        dimension=ParameterDimension.TEXT,
        canonical_unit=None,
        expected_qualifiers=["min", "max", "nominal"],
        key_conditions=["package"],
        description=(
            "封装高度公差（如 ±0.06 mm、+0.10/-0.05 mm，或高度仅给上限时标注为 MAX）。"
        ),
    ),
    "tc_max": ParameterSpec(
        key="tc_max",
        display_name="最高壳温 (Maximum Case Temperature)",
        symbols=["TC_MAX", "TC(max)", "Tc.max", "TCMAX", "TC"],
        aliases=[
            "Maximum case temperature",
            "Case temperature maximum",
            "Operating case temperature",
            "最高壳温",
            "最大壳温",
            "壳温上限",
        ],
        allowed_domains=[
            SectionDomain.ABSOLUTE_MAX_RATINGS,
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.THERMAL_CHARACTERISTICS,
        ],
        dimension=ParameterDimension.TEMPERATURE,
        canonical_unit="C",
        expected_qualifiers=["max"],
        key_conditions=["package"],
        description="器件允许的最高壳温 Tc,max（注意与工作环境温度 TA 和结温 TJ 区分）。",
    ),
    "tj_max": ParameterSpec(
        key="tj_max",
        display_name="最高结温 (Maximum Junction Temperature)",
        symbols=["TJ_MAX", "TJ(max)", "Tj.max", "TJMAX", "TJ"],
        aliases=[
            "Maximum junction temperature",
            "Junction temperature maximum",
            "Maximum operating junction temperature",
            "最高结温",
            "最大结温",
            "结温上限",
        ],
        allowed_domains=[
            SectionDomain.ABSOLUTE_MAX_RATINGS,
            SectionDomain.RECOMMENDED_OPERATING,
            SectionDomain.THERMAL_CHARACTERISTICS,
        ],
        dimension=ParameterDimension.TEMPERATURE,
        canonical_unit="C",
        expected_qualifiers=["max"],
        key_conditions=["grade"],
        description=(
            "器件允许的最高结温 Tj,max（优先区分推荐工作结温上限与绝对最大结温上限，"
            "不含存储温度 Tstg）。"
        ),
    ),
    "r_theta_jt": ParameterSpec(
        key="r_theta_jt",
        display_name="结到顶部热特征参数/热阻 (Junction-to-Top Thermal Parameter)",
        symbols=["ΨJT", "ψJT", "Psi_JT", "RθJT", "θJT", "Rjt"],
        aliases=[
            "Rtheta_JT",
            "Junction-to-top characterization parameter",
            "Junction-to-top thermal resistance",
            "Thermal characterization parameter top",
            "结到顶部热阻",
            "结到顶面热特征参数",
            "热阻 RjT",
        ],
        allowed_domains=[
            SectionDomain.THERMAL_CHARACTERISTICS,
            SectionDomain.ABSOLUTE_MAX_RATINGS,
            SectionDomain.PACKAGE_ORDERING,
        ],
        dimension=ParameterDimension.THERMAL_RESISTANCE,
        canonical_unit="C/W",
        expected_qualifiers=["typ", "max", "nominal"],
        key_conditions=["package"],
        description="结到封装顶面的热特征参数 ΨJT 或热阻 RθJT（单位 °C/W 或 K/W）。",
    ),
    "r_theta_jc": ParameterSpec(
        key="r_theta_jc",
        display_name="结到壳热阻 (Junction-to-Case Thermal Resistance)",
        symbols=["RθJC", "θJC", "Rjc", "RθJC(top)", "RθJC(bot)", "RthJC", "Rth(j-c)"],
        aliases=[
            "Rtheta_JC",
            "Junction-to-case thermal resistance",
            "Junction-to-case (top) thermal resistance",
            "Junction-to-case (bottom) thermal resistance",
            "Junction-to-exposed-pad thermal resistance",
            "结到壳热阻",
            "结壳热阻",
            "热阻 Rjc",
        ],
        allowed_domains=[
            SectionDomain.THERMAL_CHARACTERISTICS,
            SectionDomain.ABSOLUTE_MAX_RATINGS,
            SectionDomain.PACKAGE_ORDERING,
        ],
        dimension=ParameterDimension.THERMAL_RESISTANCE,
        canonical_unit="C/W",
        expected_qualifiers=["typ", "max", "nominal"],
        key_conditions=["package", "top_or_bottom"],
        description=(
            "结到外壳热阻 RθJC（单位 °C/W 或 K/W；若手册同时给出 top 和 bottom / exposed pad，"
            "必须拆成两条独立记录并在条件中注明 top / bottom）。"
        ),
    ),
    "r_theta_jb": ParameterSpec(
        key="r_theta_jb",
        display_name="结到板热阻 (Junction-to-Board Thermal Resistance)",
        symbols=["RθJB", "θJB", "Rjb", "RthJB", "Rth(j-b)"],
        aliases=[
            "Rtheta_JB",
            "Junction-to-board thermal resistance",
            "Junction-to-board characterization parameter",
            "结到板热阻",
            "结板热阻",
            "热阻 Rjb",
        ],
        allowed_domains=[
            SectionDomain.THERMAL_CHARACTERISTICS,
            SectionDomain.ABSOLUTE_MAX_RATINGS,
            SectionDomain.PACKAGE_ORDERING,
        ],
        dimension=ParameterDimension.THERMAL_RESISTANCE,
        canonical_unit="C/W",
        expected_qualifiers=["typ", "max", "nominal"],
        key_conditions=["package"],
        description="结到 PCB 电路板热阻 RθJB（单位 °C/W 或 K/W）。",
    ),
    "r_theta_ja": ParameterSpec(
        key="r_theta_ja",
        display_name="结到环境热阻 (Junction-to-Ambient Thermal Resistance)",
        symbols=["RθJA", "θJA", "Rja", "RthJA", "Rth(j-a)"],
        aliases=[
            "Rtheta_JA",
            "Junction-to-ambient thermal resistance",
            "Thermal resistance junction to ambient",
            "结到环境热阻",
            "结环境热阻",
            "热阻 Rja",
        ],
        allowed_domains=[
            SectionDomain.THERMAL_CHARACTERISTICS,
            SectionDomain.ABSOLUTE_MAX_RATINGS,
            SectionDomain.PACKAGE_ORDERING,
        ],
        dimension=ParameterDimension.THERMAL_RESISTANCE,
        canonical_unit="C/W",
        expected_qualifiers=["typ", "max", "nominal"],
        key_conditions=["package", "board_type", "airflow"],
        description="结到环境空气热阻 RθJA（单位 °C/W 或 K/W，注意保留测试板层数或风速条件）。",
    ),
}


_LOOKUP_STRIP_RE = re.compile(r"[\s_()（）\-{}~`$\\/,.:;]+")
_PAREN_SEGMENT_RE = re.compile(r"[（(]([^()（）]+)[)）]")
_NON_ALNUM_ASCII_RE = re.compile(r"[^a-z0-9]+")


def _normalize_lookup_token(text: str) -> str:
    return _LOOKUP_STRIP_RE.sub("", text.strip().lower())


def _split_name_parts(name: str) -> tuple[str, list[str]]:
    """Split '关断电流 (ISD)' into base name '关断电流' and parenthetical tokens ['ISD']."""
    parens = [m.group(1).strip() for m in _PAREN_SEGMENT_RE.finditer(name) if m.group(1).strip()]
    base = _PAREN_SEGMENT_RE.sub(" ", name)
    base = re.sub(r"\s+", " ", base).strip()
    return base, parens


def _make_free_form_key(name: str, existing_keys: set[str]) -> str:
    cleaned = re.sub(r"\s+", " ", name.strip())
    is_pure_ascii = all(ord(ch) < 128 for ch in cleaned)
    ascii_slug = _NON_ALNUM_ASCII_RE.sub("_", cleaned.lower()).strip("_")
    if is_pure_ascii and ascii_slug:
        candidate = ascii_slug if ascii_slug[0].isalpha() else f"p_{ascii_slug}"
        candidate = candidate[:110]
        if candidate in existing_keys:
            candidate = f"{candidate}_custom"
        return candidate
    digest = hashlib.sha256(cleaned.lower().encode("utf-8")).hexdigest()[:8]
    if ascii_slug:
        hint = ascii_slug[:40]
        candidate = f"custom_{hint}_{digest}"
    else:
        candidate = f"custom_{digest}"
    return candidate


def _build_builtin_profiles() -> dict[str, ParameterProfile]:
    definitions = [
        ParameterProfile(
            profile_id="ldo",
            device_type="ldo",
            display_name="LDO 线性稳压器核心参数模板",
            description=(
                "覆盖 LDO 输入/输出电压、压差、静态电流、最小输入/输出电容、"
                "最大输出电流与工作温度。"
            ),
            schema_version=DEFAULT_SCHEMA_VERSION,
            parameters=[
                _COMMON_SPECS[key]
                for key in (
                    "supply_voltage_operating",
                    "vin_abs_max",
                    "output_voltage",
                    "dropout_voltage",
                    "quiescent_current",
                    "output_current_max",
                    "min_output_capacitor",
                    "min_input_capacitor",
                    "operating_temperature",
                )
            ],
        ),
        ParameterProfile(
            profile_id="mosfet",
            device_type="mosfet",
            display_name="MOSFET 核心参数模板",
            description=(
                "覆盖耐压 VDS/VGS、栅源阈值电压 VGS(th)、导通电阻 RDS(on)、"
                "持续电流、总栅电荷与温度。"
            ),
            schema_version=DEFAULT_SCHEMA_VERSION,
            parameters=[
                _COMMON_SPECS[key]
                for key in (
                    "vds_max",
                    "vgs_max",
                    "vgs_th",
                    "rds_on",
                    "id_continuous",
                    "qg_total",
                    "operating_temperature",
                )
            ],
        ),
        ParameterProfile(
            profile_id="logic_interface",
            device_type="logic_interface",
            display_name="逻辑/接口芯片核心参数模板",
            description="覆盖供电电压、VOH/VOL/VIH/VIL 电平阈值、传输延迟、静态电流与工作温度。",
            schema_version=DEFAULT_SCHEMA_VERSION,
            parameters=[
                _COMMON_SPECS[key]
                for key in (
                    "supply_voltage_operating",
                    "vin_abs_max",
                    "voh",
                    "vol",
                    "vih",
                    "vil",
                    "quiescent_current",
                    "propagation_delay",
                    "operating_temperature",
                )
            ],
        ),
        ParameterProfile(
            profile_id="crystal",
            device_type="crystal",
            display_name="晶振核心参数模板",
            description=(
                "覆盖标称频率 F0、负载电容 CL、最大 ESR、并联电容 C0、"
                "晶体类型、振荡模式与工作温度。"
            ),
            schema_version=DEFAULT_SCHEMA_VERSION,
            parameters=[
                _COMMON_SPECS[key]
                for key in (
                    "nominal_frequency",
                    "load_capacitance",
                    "esr_max",
                    "shunt_capacitance",
                    "crystal_type",
                    "oscillation_mode",
                    "operating_temperature",
                )
            ],
        ),
        ParameterProfile(
            profile_id="fuse",
            device_type="fuse",
            display_name="保险丝核心参数模板",
            description="覆盖额定电流、额定电压、主体材质与工作温度。",
            schema_version=DEFAULT_SCHEMA_VERSION,
            parameters=[
                _COMMON_SPECS[key]
                for key in (
                    "rated_current",
                    "rated_voltage",
                    "body_material",
                    "operating_temperature",
                )
            ],
        ),
        ParameterProfile(
            profile_id="generic_ic",
            device_type="generic_ic",
            display_name="通用 IC 基础规格模板",
            description="适用于未细分器件类别时的通用电源、电平与工作温度参数提取。",
            schema_version=DEFAULT_SCHEMA_VERSION,
            parameters=[
                _COMMON_SPECS[key]
                for key in (
                    "supply_voltage_operating",
                    "vin_abs_max",
                    "quiescent_current",
                    "voh",
                    "vol",
                    "vih",
                    "vil",
                    "operating_temperature",
                )
            ],
        ),
        ParameterProfile(
            profile_id="thermal_package",
            device_type="thermal_package",
            display_name="热特性与封装外形模板",
            description=(
                "覆盖封装类型、外形长宽高及高度公差、工作温度、最高壳温 Tc.max、"
                "最高结温 Tj.max 及热阻 RjT/Rjc/Rjb/Rja，适用于单板热设计器件信息表提取。"
            ),
            schema_version=DEFAULT_SCHEMA_VERSION,
            parameters=[
                _COMMON_SPECS[key]
                for key in (
                    "package_type",
                    "package_length",
                    "package_width",
                    "package_height",
                    "package_height_tolerance",
                    "operating_temperature",
                    "tc_max",
                    "tj_max",
                    "r_theta_jt",
                    "r_theta_jc",
                    "r_theta_jb",
                    "r_theta_ja",
                )
            ],
        ),
    ]
    return {profile.profile_id: profile for profile in definitions}


class ProfileRegistry:
    """In-memory registry for parameter profiles and canonical parameter specs."""

    def __init__(self, profiles: dict[str, ParameterProfile] | None = None) -> None:
        self._profiles = profiles if profiles is not None else _build_builtin_profiles()
        self._specs: dict[str, ParameterSpec] = dict(_COMMON_SPECS)
        for profile in self._profiles.values():
            for spec in profile.parameters:
                self._specs.setdefault(spec.key, spec)
        self._name_lookup = self._build_name_lookup()

    def _build_name_lookup(self) -> dict[str, ParameterSpec]:
        """Build an unambiguous normalized-token index for free-form name resolution."""
        buckets: dict[str, list[ParameterSpec]] = {}
        for spec in self._specs.values():
            tokens: list[str] = [spec.key, spec.display_name, *spec.symbols, *spec.aliases]
            base, parens = _split_name_parts(spec.display_name)
            if base:
                tokens.append(base)
            tokens.extend(parens)
            seen_for_spec: set[str] = set()
            for raw in tokens:
                norm = _normalize_lookup_token(raw)
                if len(norm) >= 2 and norm not in seen_for_spec:
                    seen_for_spec.add(norm)
                    buckets.setdefault(norm, []).append(spec)
        return {tok: specs[0] for tok, specs in buckets.items() if len(specs) == 1}

    def resolve_parameter_name(self, name: str) -> ParameterSpec:
        """Resolve a free-form parameter name/symbol to a built-in or permissive custom spec."""
        cleaned = re.sub(r"\s+", " ", name.strip())
        if not cleaned:
            raise AppError(
                code=ErrorCode.INVALID_REQUEST,
                message="parameter_names entries must not be blank",
                status_code=422,
            )
        exact = self.get_spec(cleaned.lower())
        if exact is not None:
            return exact

        base, parens = _split_name_parts(cleaned)
        for candidate in (cleaned, base, *parens):
            if not candidate:
                continue
            matched = self._name_lookup.get(_normalize_lookup_token(candidate))
            if matched is not None:
                return matched

        aliases = list(dict.fromkeys(part for part in (cleaned, base, *parens) if part))
        key = _make_free_form_key(cleaned, set(self._specs))
        return ParameterSpec(
            key=key,
            display_name=cleaned,
            symbols=[],
            aliases=aliases,
            allowed_domains=[],
            excluded_domains=[],
            dimension=ParameterDimension.TEXT,
            canonical_unit=None,
            expected_qualifiers=["min", "typ", "max", "nominal"],
            key_conditions=[],
            description=(
                f"用户自由指定的目标参数：{cleaned}。"
                "请仅从手册真实证据中抽取该参数的原文数值、单位与测试条件。"
            ),
        )

    def list_profiles(self, *, device_type: str | None = None) -> list[ParameterProfile]:
        profiles = list(self._profiles.values())
        if device_type is not None:
            normalized = device_type.strip().lower()
            profiles = [
                profile
                for profile in profiles
                if profile.device_type.lower() == normalized
                or profile.profile_id.lower() == normalized
            ]
        return profiles

    def get_profile(self, profile_id: str) -> ParameterProfile | None:
        return self._profiles.get(profile_id)

    def get_spec(self, key: str) -> ParameterSpec | None:
        return self._specs.get(key)

    def all_known_symbols(self) -> set[str]:
        symbols: set[str] = set()
        for spec in self._specs.values():
            for symbol in spec.symbols:
                symbols.add(symbol.upper())
        return symbols

    def resolve_parameters(
        self,
        *,
        profile_id: str | None = None,
        parameter_keys: Sequence[str] | None = None,
        parameter_names: Sequence[str] | None = None,
        custom_parameters: Sequence[ParameterSpec] | None = None,
    ) -> list[ParameterSpec]:
        """Resolve an ordered, deduplicated list of target ParameterSpecs."""
        resolved: dict[str, ParameterSpec] = {}
        if profile_id is not None:
            profile = self.get_profile(profile_id)
            if profile is None:
                raise AppError(
                    code=ErrorCode.NOT_FOUND,
                    message=f"unknown parameter profile: {profile_id}",
                    status_code=404,
                    details={
                        "profile_id": profile_id,
                        "available_profiles": sorted(self._profiles),
                    },
                )
            for spec in profile.parameters:
                resolved[spec.key] = spec

        if parameter_keys:
            if profile_id is not None:
                # Filter the selected profile or pull additional known specs.
                filtered: dict[str, ParameterSpec] = {}
                unknown: list[str] = []
                for key in parameter_keys:
                    matched = resolved.get(key) or self.get_spec(key)
                    if matched is None:
                        unknown.append(key)
                    else:
                        filtered[key] = matched
                if unknown:
                    raise AppError(
                        code=ErrorCode.INVALID_REQUEST,
                        message="unknown parameter_keys requested",
                        status_code=422,
                        details={"unknown_parameter_keys": unknown},
                    )
                resolved = filtered
            else:
                unknown = []
                for key in parameter_keys:
                    matched = self.get_spec(key)
                    if matched is None:
                        unknown.append(key)
                    else:
                        resolved[key] = matched
                if unknown:
                    raise AppError(
                        code=ErrorCode.INVALID_REQUEST,
                        message="unknown parameter_keys requested",
                        status_code=422,
                        details={"unknown_parameter_keys": unknown},
                    )

        if parameter_names:
            for name in parameter_names:
                spec = self.resolve_parameter_name(name)
                resolved[spec.key] = spec

        if custom_parameters:
            for spec in custom_parameters:
                resolved[spec.key] = spec

        if not resolved:
            raise AppError(
                code=ErrorCode.INVALID_REQUEST,
                message=(
                    "at least one of profile_id, parameter_keys, parameter_names, "
                    "or custom_parameters is required"
                ),
                status_code=422,
            )
        return list(resolved.values())
