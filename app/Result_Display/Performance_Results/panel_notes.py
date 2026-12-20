"""链路质量与端到端性能图共用的横轴说明排版。"""
import re


# 修改开始：按字体和子图实际宽度排列说明，尽量让完整的短段共用一行。
def pack_notes(ax, entries, prefix="", separator="  ｜  "):
    renderer = ax.figure.canvas.get_renderer()
    font = ax.xaxis.label.get_fontproperties()
    available = ax.get_window_extent(renderer).width * 0.97

    def fits(text):
        width, _, _ = renderer.get_text_width_height_descent(text, font, ismath=False)
        return width <= available

    lines = []
    line = ""
    for entry in entries:
        candidate = line + separator + entry if line else prefix + entry
        if fits(candidate):
            line = candidate
            continue
        if line:
            lines.append(line)
            candidate = entry
        if fits(candidate):
            line = candidate
            continue

        # 单条说明超宽时才拆分，优先保留时间范围、卫星编号等完整字段。
        line = ""
        for token in re.findall(r"[A-Za-z0-9_./+–-]+|.", candidate):
            for chunk in ([token] if len(token) == 1 or fits(token) else token):
                if line and not fits(line + chunk):
                    lines.append(line.rstrip())
                    line = ""
                if line or not chunk.isspace():
                    line += chunk
    if line:
        lines.append(line)
    return lines
# 修改结束：保留所有条目，按输入顺序自动换行。
