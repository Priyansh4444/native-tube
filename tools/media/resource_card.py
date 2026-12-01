#!/usr/bin/env python3
"""Draw the X draft's live YouTube resource card from its verified medians."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


FONTS = Path(__file__).resolve().parents[2] / "assets/fonts"

S = 2  # 2x supersampling for razor-sharp typography
W = 1600
BG = (0, 0, 0)
CARD = (13, 13, 13)
ROW_ALT = (20, 20, 20)
HEAD_BG = (24, 24, 24)
BORDER = (42, 42, 42)
DIVIDER = (34, 34, 34)
WHITE = (255, 255, 255)
INK_SOFT = (224, 224, 224)
MUTED = (158, 158, 158)
DIM = (120, 120, 120)
MINT = (79, 227, 176)


def font(px, weight="regular"):
    weights = {"regular": 400, "medium": 500, "bold": 700}
    face = ImageFont.truetype(str(FONTS / "GoogleSans-Variable.ttf"), int(px * S))
    face.set_variation_by_axes([18, weights[weight], 0])
    return face


def wrap_lines(draw, text, fnt, max_w):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split():
            trial = f"{cur} {word}".strip()
            if draw.textlength(trial, font=fnt) > max_w and cur:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        lines.append(cur)
    return lines


def render_table(
    output: Path,
    title,
    subtitle,
    columns,       # list of (label, width_px, color, align)
    rows,          # list of list of cells: str or (main_str, sub_str, color_override, bold_bool)
    footer="",
):
    pad_x = 64 * S
    pad_top = 56 * S
    pad_bot = 52 * S
    table_w = W * S - 2 * pad_x
    total_col_w = sum(c[1] for c in columns)
    col_ws = [round(c[1] / total_col_w * table_w) for c in columns]
    col_ws[-1] += table_w - sum(col_ws)

    # Measure row heights before allocating the final image.
    tmp = Image.new("RGB", (W * S, 200), BG)
    td = ImageDraw.Draw(tmp)
    f_sub = font(22, "regular")
    f_head = font(22, "bold")
    f_cell = font(22, "medium")
    f_cell_b = font(23, "bold")
    f_cell_sub = font(17, "regular")
    f_foot = font(18, "regular")

    header_h = 62 * S
    cell_pad_x = 20 * S
    cell_pad_y = 18 * S
    line_gap = 6 * S

    row_layouts = []
    for row in rows:
        max_h = 0
        parsed_cells = []
        for idx, cell in enumerate(row):
            cw = col_ws[idx] - 2 * cell_pad_x
            if isinstance(cell, str):
                main_t, sub_t, col_ov, is_b = cell, None, None, (idx == 0)
            else:
                main_t = cell[0]
                sub_t = cell[1] if len(cell) > 1 else None
                col_ov = cell[2] if len(cell) > 2 else None
                is_b = cell[3] if len(cell) > 3 else (idx == 0)
            mf = f_cell_b if is_b else f_cell
            mlines = wrap_lines(td, main_t, mf, cw)
            slines = wrap_lines(td, sub_t, f_cell_sub, cw) if sub_t else []
            h = len(mlines) * (28 * S) + (len(mlines) - 1) * line_gap
            if slines:
                h += 6 * S + len(slines) * (22 * S) + (len(slines) - 1) * (4 * S)
            max_h = max(max_h, h + 2 * cell_pad_y)
            parsed_cells.append((mlines, slines, mf, col_ov))
        row_layouts.append((max(max_h, 66 * S), parsed_cells))

    title_h = 54 * S
    sub_h = 34 * S if subtitle else 0
    gap_after_head = 28 * S
    table_h = header_h + sum(rh for rh, _ in row_layouts)
    foot_h = (40 * S) if footer else 0
    total_h = pad_top + title_h + sub_h + gap_after_head + table_h + foot_h + pad_bot

    img = Image.new("RGB", (W * S, total_h), BG)
    d = ImageDraw.Draw(img)

    y = pad_top
    title_size = 42
    title_font = font(title_size, "bold")
    while td.textlength(title, font=title_font) > table_w and title_size > 28:
        title_size -= 2
        title_font = font(title_size, "bold")
    d.text((pad_x, y), title, font=title_font, fill=WHITE)
    y += title_h
    if subtitle:
        d.text((pad_x, y), subtitle, font=f_sub, fill=MUTED)
        y += sub_h
    y += gap_after_head

    # Table outer card
    ty0 = y
    d.rounded_rectangle((pad_x, ty0, pad_x + table_w, ty0 + table_h), radius=16 * S, fill=CARD, outline=BORDER, width=2)

    # Header bar
    d.rounded_rectangle((pad_x + 2, ty0 + 2, pad_x + table_w - 2, ty0 + header_h), radius=14 * S, fill=HEAD_BG)
    d.rectangle((pad_x + 2, ty0 + header_h - 14 * S, pad_x + table_w - 2, ty0 + header_h), fill=HEAD_BG)
    d.line((pad_x, ty0 + header_h, pad_x + table_w, ty0 + header_h), fill=BORDER, width=2)

    cx = pad_x
    for (col_lbl, _, col_color, align), cw in zip(columns, col_ws):
        if align == "right":
            tw = d.textlength(col_lbl, font=f_head)
            d.text((cx + cw - cell_pad_x - tw, ty0 + 18 * S), col_lbl, font=f_head, fill=col_color)
        elif align == "center":
            tw = d.textlength(col_lbl, font=f_head)
            d.text((cx + (cw - tw) / 2, ty0 + 18 * S), col_lbl, font=f_head, fill=col_color)
        else:
            d.text((cx + cell_pad_x, ty0 + 18 * S), col_lbl, font=f_head, fill=col_color)
        cx += cw

    # Rows
    ry = ty0 + header_h
    for r_idx, (rh, parsed_cells) in enumerate(row_layouts):
        if r_idx % 2 == 1:
            if r_idx == len(row_layouts) - 1:
                d.rounded_rectangle((pad_x + 2, ry, pad_x + table_w - 2, ry + rh - 2), radius=14 * S, fill=ROW_ALT)
                d.rectangle((pad_x + 2, ry, pad_x + table_w - 2, ry + 14 * S), fill=ROW_ALT)
            else:
                d.rectangle((pad_x + 2, ry, pad_x + table_w - 2, ry + rh), fill=ROW_ALT)
        if r_idx > 0:
            d.line((pad_x + 2, ry, pad_x + table_w - 2, ry), fill=DIVIDER, width=2)

        cx = pad_x
        for c_idx, ((mlines, slines, mf, col_ov), (_, _, _, align), cw) in enumerate(zip(parsed_cells, columns, col_ws)):
            block_h = len(mlines) * (28 * S) + (len(mlines) - 1) * line_gap
            if slines:
                block_h += 6 * S + len(slines) * (22 * S) + (len(slines) - 1) * (4 * S)
            cy = ry + (rh - block_h) / 2
            ink = col_ov or (WHITE if c_idx == 0 else INK_SOFT)
            for ml in mlines:
                tw = d.textlength(ml, font=mf)
                tx = cx + cell_pad_x if align == "left" else (cx + cw - cell_pad_x - tw if align == "right" else cx + (cw - tw) / 2)
                d.text((tx, cy), ml, font=mf, fill=ink)
                cy += 28 * S + line_gap
            for sl in slines:
                tw = d.textlength(sl, font=f_cell_sub)
                tx = cx + cell_pad_x if align == "left" else (cx + cw - cell_pad_x - tw if align == "right" else cx + (cw - tw) / 2)
                d.text((tx, cy), sl, font=f_cell_sub, fill=MUTED)
                cy += 22 * S + 4 * S
            cx += cw
        ry += rh

    if footer:
        d.text((pad_x, ty0 + table_h + 22 * S), footer, font=f_foot, fill=DIM)

    output.parent.mkdir(parents=True, exist_ok=True)
    img.resize((W, total_h // S), Image.LANCZOS).save(output, optimize=True)
