"""独立汇总 2201 的 Quality 和 System_Max_Rate 明细。"""

import csv
import math
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Color, Font, NamedStyle, PatternFill, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("请先安装 Excel 导出组件：python -m pip install openpyxl")


QUALITY = Path(__file__).resolve().parents[1] / "Output_Files" / "Quality"
SYSTEMS = ("WB1", "WB2", "REL", "XW")
KINDS = ("Flying_Terminal", "Fixed_Terminal", "TTC_Station")
LINKS = ("Uplink_Service", "Downlink_Service", "Uplink_Signaling", "Downlink_Signaling")
HEADER = ("Object_Type", "Object_ID", "Link", "Direction", "Traffic_Type", "System_ID",
          "Total_Steps", "Evaluated_Steps", "Available_Steps", "Metric", "Valid_Samples",
          "Min", "Arithmetic Mean (direct average in original units)",
          "Linear Mean (average in linear units, convert back to dB-Hz or dB)",
          "Max", "Failure_Reason")


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = set(reader.fieldnames or ())
        rows = list(reader)
    if not rows:
        raise ValueError(f"{path} 没有明细记录")
    if any(None in row or None in row.values() for row in rows):
        raise ValueError(f"{path} 存在列数与表头不一致的记录")

    return fields, rows


def statistics_for(rows, key, reason_key, beam_key=None):
    values = []
    reasons = Counter()
    logarithmic = key.endswith(("_C_N0_dB_Hz", "_Link_Margin"))
    for row in rows:
        try:
            number = float(row[key])
        except ValueError:
            number = math.nan
        if math.isfinite(number):
            values.append(number)
        else:
            reason = row.get(reason_key, "").strip()
            if not reason and beam_key:
                if not row.get("Serving_Satellite_ID", "").strip():
                    reason = "no_serving_satellite_id"
                elif not row.get(beam_key, "").strip():
                    reason = "no_serving_beam_id"
            reasons[reason or "no_valid_value_reason_not_recorded"] += 1
    failure = "; ".join(f"{reason}: {n}" for reason, n in reasons.items()) or "-"
    if not values:
        return 0, "N/A", "N/A", "N/A" if logarithmic else "-", "N/A", failure
    peak = max(values)
    linear_mean = "-"
    if logarithmic:
        # 以最大值为参考进行线性化，避免直接求 10**(x/10) 时溢出。
        ratios = (10 ** ((x - peak) / 10) for x in values)
        linear_mean = peak + 10 * math.log10(math.fsum(ratios) / len(values))
    return len(values), min(values), math.fsum(values) / len(values), linear_mean, peak, failure


def rate_groups(path, rows):
    source = path.parents[2] / "System_Max_Rate" / path.parent.name / path.name
    if not source.is_file():
        print(f"缺少最大速率明细，仅统计链路质量：{source}", file=sys.stderr)
        return {}
    fields, rates = read_rows(source)
    required = {"system_id", "time_s"} | {rate_key(link) for link in LINKS}
    if not required <= fields:
        raise ValueError(f"{source} 缺少字段：{sorted(required - fields)}")
    groups = {}
    for row in rates:
        groups.setdefault(row["system_id"], []).append(row)
    times = sorted(float(row["Time"]) for row in rows)
    for system, samples in list(groups.items()):
        if sorted(float(row["time_s"]) for row in samples) != times:
            print(f"{source} {system} 时间步不匹配，跳过该系统最大速率", file=sys.stderr)
            del groups[system]
    return groups


def rate_key(link):
    direction, traffic = link.lower().split("_")
    return f"{traffic}_{direction}_max_information_rate_kbps"


def summarize_file(path, rows, fields):
    for link in LINKS:
        # 2201 的业务余量和可用标志不带 Service。
        prefix = link.replace("_Service", "")
        flag = f"Is_{prefix}_Link_Available"
        metrics = {
            "C_N0_dB_Hz": f"{link}_C_N0_dB_Hz",
            "Link_Margin_dB": f"{prefix}_Link_Margin",
            "Selected_Information_Rate_bps": f"{link}_Selected_Information_Rate_bps",
        }
        missing = ({flag} | set(metrics.values())) - fields
        if missing:
            raise ValueError(f"{path} 缺少字段：{', '.join(sorted(missing))}")

        evaluated = available = 0
        for line, row in enumerate(rows, 2):
            value = row[flag].strip().lower()
            if value in ("", "none", "nan"):
                continue
            if value not in ("true", "false", "1", "0"):
                raise ValueError(f"{path} 第{line}行 {flag} 无法识别：{value}")
            evaluated += 1
            available += value in ("true", "1")
        identity = (path.parent.name, path.stem, link, *link.split("_"))
        side = "Rx" if link.startswith("Uplink") else "Tx"
        beam_key = f"Serving_{prefix}_{side}_Beam_ID"
        for metric, key in metrics.items():
            # C/N0 在选档之前计算，不能把后续带宽分配失败当成它缺失的原因。
            reason_key = None if metric == "C_N0_dB_Hz" else f"{link}_Bandwidth_Failure_Reason"
            yield (*identity, "Serving", len(rows), evaluated, available,
                   metric, *statistics_for(rows, key, reason_key, beam_key))


def average_rate(samples, link):
    key = rate_key(link)
    values = []
    for sample in samples:
        try:
            value = float(sample[key])
        except ValueError:
            continue
        if math.isfinite(value):
            values.append(value)
    return math.fsum(values) / len(values) if values else "N/A"


def object_order(path):
    kind = path.parent.name
    suffix = path.stem.split("_")[-1]
    return (KINDS.index(kind) if kind in KINDS else len(KINDS),
            kind, int(suffix) if suffix.isdigit() else -1, path.stem)


def write_workbook(temp, files):
    book = Workbook()
    detail = book.active
    detail.title = "Link_Quality"
    summary = book.create_sheet("System_Max_Rate")
    edge = Side(style="thin", color="FFCAD5DE")
    border = Border(left=edge, right=edge, top=edge, bottom=edge)

    def style(name, bold=False, size=10, background=None, color=None, wrap=False, fmt="General"):
        result = NamedStyle(name=name, border=border, number_format=fmt)
        result.font = Font(name="Calibri", size=size, bold=bold, family=2,
                           color=color or Color(theme=1), scheme="minor")
        result.alignment = Alignment(horizontal="center", vertical="center", wrap_text=wrap)
        if background:
            result.fill = PatternFill("solid", fgColor=background)
        book.add_named_style(result)
        return name

    title = style("title", True, 14, "FF253E51", "FFFFFFFF")
    header = style("header", bold=True, wrap=True, background="FFDCE9EF", color="FF17364A")
    cell = style("body")
    label = style("label", bold=True, background="FFEFF5F8")
    rate = style("rate", fmt="0.00", color="FF115C55")
    missing = style("missing", color="FF687681", background="FFF4F5F6")

    def write(sheet, row, col, value, cell_style):
        item = sheet.cell(row, col, value)
        if isinstance(value, str):
            item.data_type = "s"
        item.style = cell_style

    for sheet, widths, caption, columns in (
        (detail, [20, 25, 24, 14, 16, 14, 16, 20, 20, 38, 18, 23, 29, 32, 23, 55],
         "Link Quality Statistics", HEADER),
        (summary, [22, 25, 24, 18, 18, 18, 18], "Average Maximum Supported Information Rate (kbps)",
         ["Object Type", "Object ID", "Link"] +
         [f"System {i}\n({system})" for i, system in enumerate(SYSTEMS, 1)]),
    ):
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = "D3"
        sheet.page_setup.orientation = "landscape"
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.print_title_rows = "1:2"
        sheet.page_margins.left = sheet.page_margins.right = 0.7
        for col, width in enumerate(widths, 1):
            # 保持原工作簿按 Calibri 11 字宽计算的单元格边距。
            sheet.column_dimensions[get_column_letter(col)].width = width + 0.7109375
        sheet.row_dimensions[1].height = 30
        write(sheet, 1, 1, caption, title)
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(columns))
        sheet.row_dimensions[2].height = 52 if sheet is detail else 35
        for col, value in enumerate(columns, 1):
            write(sheet, 2, col, value, header)

    line = start = 3
    for path in files:
        fields, rows = read_rows(path)
        groups = rate_groups(path, rows)
        for record in summarize_file(path, rows, fields):
            for col, value in enumerate(record, 1):
                write(detail, line, col, value, cell)
            line += 1
        for col, value in enumerate((path.parent.name, path.stem), 1):
            write(summary, start, col, value, label)
            summary.merge_cells(start_row=start, start_column=col,
                                end_row=start + len(LINKS) - 1, end_column=col)
        for row, link in enumerate(LINKS, start):
            summary.row_dimensions[row].height = 19
            write(summary, row, 3, link.replace("_", " "), cell)
            for col, system in enumerate(SYSTEMS, 4):
                value = average_rate(groups.get(system, ()), link)
                write(summary, row, col, value, missing if value == "N/A" else rate)
        start += len(LINKS)
    detail.auto_filter.ref = f"A2:{get_column_letter(len(HEADER))}{line - 1}"
    book.save(temp)


def export_quality_summary(directory=QUALITY):
    # 只读取对象子目录，不把上次生成的汇总表当作输入。
    files = sorted(directory.glob("*/*.csv"), key=object_order)
    if not files:
        raise FileNotFoundError(f"{directory} 的对象子目录下没有 CSV 明细")
    target = directory.parent / "Quality_Summary.xlsx"
    # 所有明细成功处理后再替换，避免失败时破坏上一份结果。
    with TemporaryDirectory(dir=target.parent) as work:
        temp = Path(work) / target.name
        write_workbook(temp, files)
        temp.replace(target)
    print(f"统计完成：{len(files)} 个对象。结果：{target}")


if __name__ == "__main__":
    try:
        export_quality_summary()
    except (OSError, ValueError, csv.Error) as exc:
        sys.exit(f"统计失败：{exc}")
