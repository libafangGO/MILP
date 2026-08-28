"""Build the 15-minute execution audit Word document from exported JSON data."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
INPUT = ROOT / "docs/generated/execution_audit_2026-08-08_to_16.json"
OUTPUT = ROOT / "docs/generated/2026-08-08至16日执行层逐点审计计算过程版.docx"

BLUE = "1F4D78"
LIGHT_BLUE = "E8EEF5"
LIGHT_GRAY = "F2F4F7"
RED = "9B1C1C"
MUTED = "505A66"

REASON_TEXT = {
    "PLAN_FOLLOWED": "未调整：计划功率位于可执行区间内",
    "DAY_AHEAD_PLAN_DEVIATION": "已调整：计划功率超出当前可执行区间",
    "TERMINAL_SOC_GUARD": "已调整：终端 SOC 可达性保护",
    "TERMINAL_SOC_UNREACHABLE": "已调整：终端 SOC 目标不可完全达到",
    "DR_COMMITMENT_CORRECTION": "已调整：需求响应承诺",
    "GRID_IMPORT_CAP_CORRECTION": "已调整：购电上限承诺",
    "CORE_TARGET_UNREACHABLE": "降级：业务承诺不可完全达到",
    "COMMITMENT_TERMINAL_SOC_CONFLICT": "降级：业务承诺与终端 SOC 冲突",
}


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_cell_width(cell, width_twips: int) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(width_twips))
    tc_w.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths: list[int]) -> None:
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.first_child_found_in("w:tblInd")
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")
    layout = tbl_pr.first_child_found_in("w:tblLayout")
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")
    grid = table._tbl.tblGrid
    for col, width in zip(grid.gridCol_lst, widths, strict=True):
        col.set(qn("w:w"), str(width))
    for row in table.rows:
        for cell, width in zip(row.cells, widths, strict=True):
            set_cell_width(cell, width)


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_cell_margins(cell) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    margins = tc_pr.first_child_found_in("w:tcMar")
    if margins is None:
        margins = OxmlElement("w:tcMar")
        tc_pr.append(margins)
    for side, value in {"top": 45, "bottom": 45, "start": 70, "end": 70}.items():
        node = margins.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            margins.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_run(run, *, size: float, bold: bool = False, color: str = "000000") -> None:
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def write_cell(cell, text: str, *, size: float = 6.5, bold: bool = False, color: str = "000000") -> None:
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    set_cell_margins(cell)
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run(text)
    set_run(run, size=size, bold=bold, color=color)


def add_heading(doc: Document, text: str, level: int) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(10 if level == 1 else 6)
    paragraph.paragraph_format.space_after = Pt(4)
    run = paragraph.add_run(text)
    set_run(run, size=15 if level == 1 else 11.5, bold=True, color=BLUE)


def add_text(doc: Document, text: str, *, bold: bool = False, color: str = "000000") -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.line_spacing = 1.12
    run = paragraph.add_run(text)
    set_run(run, size=9.5, bold=bold, color=color)


def add_summary_table(doc: Document, summaries: list[dict[str, object]]) -> None:
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    headers = ["日期", "策略", "计划 ID", "修正点数"]
    widths = [1300, 1800, 4100, 1100]
    for cell, header in zip(table.rows[0].cells, headers, strict=True):
        set_cell_shading(cell, LIGHT_BLUE)
        write_cell(cell, header, size=8, bold=True, color=BLUE)
    set_repeat_table_header(table.rows[0])
    for item in summaries:
        cells = table.add_row().cells
        values = [
            str(item["day"]),
            str(item["objective_profile"]),
            str(item["plan_id"]),
            str(item["adjusted_points"]),
        ]
        for cell, value in zip(cells, values, strict=True):
            write_cell(cell, value, size=8)
    set_table_geometry(table, widths)


def format_range(values: list[object]) -> str:
    return f"[{values[0]}, {values[1]}]"


def annotation(row: dict[str, object]) -> str:
    reasons = [str(value) for value in row["reason_codes"]]
    if not bool(row["adjusted"]):
        return "否 / 计划跟随"
    labels = [REASON_TEXT.get(reason, reason) for reason in reasons]
    return "是 / " + "；".join(labels)


def add_daily_table(doc: Document, rows: list[dict[str, object]]) -> None:
    headers = [
        "时刻",
        "预测负荷\n(kW)",
        "实际负荷\n(kW)",
        "负荷偏差\n(kW)",
        "预测光伏\n(kW)",
        "实际光伏\n(kW)",
        "光伏偏差\n(kW)",
        "计划功率\n(kW)",
        "执行功率\n(kW)",
        "计划 SOC\n(%)",
        "执行 SOC\n(%)",
        "最终可执行区间\n(kW)",
        "是否调整",
        "判定/原因",
    ]
    widths = [500, 600, 600, 600, 500, 500, 500, 550, 550, 450, 450, 1050, 450, 3150]
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    header_cells = table.rows[0].cells
    for cell, header in zip(header_cells, headers, strict=True):
        set_cell_shading(cell, BLUE)
        write_cell(cell, header, size=6.7, bold=True, color="FFFFFF")
    set_repeat_table_header(table.rows[0])

    for row in rows:
        cells = table.add_row().cells
        values = [
            str(row["time"]),
            f"{float(row['forecast_load_kw']):.1f}",
            f"{float(row['actual_load_kw']):.1f}",
            f"{float(row['load_deviation_kw']):+.1f}",
            f"{float(row['forecast_pv_kw']):.1f}",
            f"{float(row['actual_pv_kw']):.1f}",
            f"{float(row['pv_deviation_kw']):+.1f}",
            f"{float(row['planned_power_kw']):.1f}",
            f"{float(row['executed_power_kw']):.1f}",
            f"{float(row['planned_soc_percent']):.2f}",
            f"{float(row['executed_soc_percent']):.2f}",
            format_range(row["feasible_range"]),
            "是" if row["adjusted"] else "否",
            annotation(row),
        ]
        for index, (cell, value) in enumerate(zip(cells, values, strict=True)):
            changed = bool(row["adjusted"])
            if changed and index in {4, 8, 9}:
                set_cell_shading(cell, "FDECEC")
            elif index in {0, 1, 2, 3, 4, 5, 6}:
                set_cell_shading(cell, LIGHT_GRAY)
            write_cell(
                cell,
                value,
                size=6.3 if index == 9 else 6.6,
                color=RED if changed and index in {4, 8, 9} else "000000",
            )
    set_table_geometry(table, widths)


def add_simulation_table(doc: Document, rows: list[dict[str, object]]) -> None:
    headers = [
        "时刻",
        "预测负荷",
        "模拟负荷",
        "负荷偏差",
        "预测光伏",
        "模拟光伏",
        "光伏偏差",
        "计划储能",
        "执行储能",
        "计划购电",
        "模拟购电",
        "是否调整 / 原因",
    ]
    widths = [480, 700, 700, 650, 620, 620, 650, 680, 680, 680, 680, 2310]
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for cell, header in zip(table.rows[0].cells, headers, strict=True):
        set_cell_shading(cell, BLUE)
        write_cell(cell, header, size=6.5, bold=True, color="FFFFFF")
    set_repeat_table_header(table.rows[0])
    for row in rows:
        cells = table.add_row().cells
        changed = bool(row["adjusted"])
        text = "是 / " + "；".join(
            REASON_TEXT.get(str(reason), str(reason))
            for reason in row["reason_codes"]
        ) if changed else "否 / P_plan 跟随"
        values = [
            str(row["time"]),
            f"{float(row['forecast_load_kw']):.0f}",
            f"{float(row['simulated_load_kw']):.0f}",
            f"{float(row['load_deviation_kw']):+.0f}",
            f"{float(row['forecast_pv_kw']):.0f}",
            f"{float(row['simulated_pv_kw']):.0f}",
            f"{float(row['pv_deviation_kw']):+.0f}",
            f"{float(row['planned_power_kw']):.0f}",
            f"{float(row['executed_power_kw']):.0f}",
            f"{float(row['planned_grid_import_kw']):.0f}",
            f"{float(row['simulated_grid_import_kw']):.0f}",
            text,
        ]
        for index, (cell, value) in enumerate(zip(cells, values, strict=True)):
            if changed and index in {8, 11}:
                set_cell_shading(cell, "FDECEC")
            write_cell(cell, value, size=6.3, color=RED if changed and index in {8, 11} else "000000")
    set_table_geometry(table, widths)


def add_simulation_calculation_table(doc: Document, rows: list[dict[str, object]]) -> None:
    headers = [
        "时刻",
        "硬安全区间\n(kW)",
        "业务下界\n(kW)",
        "终端 SOC 区间\n(kW)",
        "最终可执行区间\n(kW)",
        "请求功率\n(kW)",
        "是否超区间",
        "执行功率\n(kW)",
        "逐点判定",
    ]
    widths = [500, 1250, 800, 1350, 1350, 750, 650, 750, 3000]
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for cell, header in zip(table.rows[0].cells, headers, strict=True):
        set_cell_shading(cell, BLUE)
        write_cell(cell, header, size=6.7, bold=True, color="FFFFFF")
    set_repeat_table_header(table.rows[0])
    for row in rows:
        cells = table.add_row().cells
        outside = bool(row["requested_outside_range"])
        adjusted = bool(row["adjusted"])
        if outside:
            decision = "请求功率超出合并区间，控制器投影/降级后执行"
        elif adjusted:
            decision = "请求功率在区间内，但降级规则产生执行偏离"
        else:
            decision = "请求功率在区间内；第 4 层保持 P_plan，负荷/光伏偏差由电网吸收"
        values = [
            str(row["time"]),
            format_range(row["physical_range"]),
            str(row["business_min_kw"]),
            format_range(row["terminal_range"]),
            format_range(row["feasible_range"]),
            f"{float(row['requested_power_kw']):.1f}",
            "是" if outside else "否",
            f"{float(row['executed_power_kw']):.1f}",
            decision,
        ]
        for index, (cell, value) in enumerate(zip(cells, values, strict=True)):
            if outside and index in {5, 6, 7, 8}:
                set_cell_shading(cell, "FDECEC")
            write_cell(cell, value, size=6.2, color=RED if outside and index in {5, 6, 7, 8} else "000000")
    set_table_geometry(table, widths)


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    section.top_margin = Inches(0.45)
    section.bottom_margin = Inches(0.45)
    section.left_margin = Inches(0.42)
    section.right_margin = Inches(0.42)
    section.header_distance = Inches(0.22)
    section.footer_distance = Inches(0.22)
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(9.5)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = footer.add_run("园区智慧能源平台 | 执行层逐点审计 | 仅供复盘")
    set_run(run, size=7.5, color=MUTED)


def main() -> int:
    payload = json.loads(INPUT.read_text(encoding="utf-8"))
    rows_by_day: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row in payload["rows"]:
        rows_by_day[row["day"]].append(row)

    doc = Document()
    configure_document(doc)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(12)
    title.paragraph_format.space_after = Pt(6)
    run = title.add_run("执行层逐点审计报告")
    set_run(run, size=22, bold=True, color=BLUE)
    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_after = Pt(12)
    run = subtitle.add_run("园区 park_demo_001 | 2026-08-08 至 2026-08-16 | 96 点/日")
    set_run(run, size=10, color=MUTED)

    add_heading(doc, "1. 审计口径", 1)
    add_text(doc, "功率符号：正值为储能放电，负值为储能充电。计划功率为日前 MILP 的储能 P_plan；执行功率为全量历史回放后的 execution_points.actual_kw。")
    add_text(doc, "本报告采用“跟随储能 P_plan”口径：在最终可执行区间内优先保持计划功率；不因实际负荷/光伏偏差单独追踪日前并网购电功率。")
    add_heading(doc, "2. 四层可执行区间计算", 1)
    add_text(doc, "第 1 层硬安全区间：由储能充/放额定功率、可用功率和当前 SOC 上下限确定。第 2 层业务承诺：需量上限或 DR 任务形成最小放电功率下界。第 3 层终端 SOC：根据剩余可充/可放能力形成终端可达区间。")
    add_text(doc, "最终可执行区间 = [max(硬安全下界、业务下界、终端 SOC 下界), min(硬安全上界、终端 SOC 上界)]。第 4 层将 P_plan 投影到该区间；区间为空时按降级规则选择偏差最小的物理可行功率。")
    add_text(doc, "表中“最终可执行区间”即上述前三层合并后的结果；“是否调整”为执行功率是否与 P_plan 不同；“判定/原因”使用当前执行记录的原因码进行中文释义。")
    add_heading(doc, "3. 每日摘要", 1)
    add_summary_table(doc, payload["daily_summaries"])

    add_heading(doc, "4. 逐点审计明细", 1)
    for day in sorted(rows_by_day):
        doc.add_page_break()
        rows = rows_by_day[day]
        adjusted_count = sum(bool(row["adjusted"]) for row in rows)
        add_heading(doc, f"{day} | 修正点 {adjusted_count}/96", 1)
        add_text(doc, "预测列来自日前计划输入快照；实际负荷/光伏来自同一时段遥测。功率和 SOC 执行列来自历史回放执行记录。")
        add_daily_table(doc, rows)

    simulation = payload.get("simulation")
    if simulation:
        doc.add_page_break()
        add_heading(doc, "5. 大偏差单日仿真（不写入数据库）", 1)
        add_text(doc, f"仿真日期：{simulation['day']}。{simulation['scenario']}")
        add_text(doc, f"当前 P_plan 跟随控制器的储能功率修正点数：{simulation['adjusted_points']}/96。表中同时展示计划与模拟后的购电功率，用于识别偏差由电网还是储能吸收。")
        add_simulation_table(doc, simulation["rows"])
        doc.add_page_break()
        add_heading(doc, "5.1 仿真日逐点可执行区间与判定过程", 1)
        add_text(doc, "请求功率在当前口径下等于 P_plan。业务下界为 -∞ 表示该点不存在需量上限或 DR 业务承诺；因此大偏差本身不改变请求功率。")
        add_simulation_calculation_table(doc, simulation["rows"])

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
