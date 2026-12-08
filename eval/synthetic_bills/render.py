"""Draws a sampled bill onto a clean page image (perturbations come later)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw

from . import fonts
from .schema import Bill

INK = (25, 25, 30)
MUTED = (105, 105, 115)
LINE = (150, 150, 160)
ACCENT = {"electricity": (22, 92, 112), "gas": (176, 92, 28), "fuel": (40, 110, 60)}
WATERMARK = "合成測試資料 SYNTHETIC — 非真實帳單"


def fmt_date(iso: str, style: str) -> str:
    d = date.fromisoformat(iso)
    if style == "roc":
        return f"{d.year - 1911}年{d.month:02d}月{d.day:02d}日"
    if style == "slash":
        return f"{d.year}/{d.month:02d}/{d.day:02d}"
    return d.isoformat()


def fmt_num(value: float | int, places: int = 0) -> str:
    return f"{value:,.{places}f}"


def _places(value: float) -> int:
    return 0 if float(value).is_integer() else len(repr(float(value)).split(".")[1])


class Page:
    def __init__(self, width: int, height: int, font_path: Path):
        self.image = Image.new("RGB", (width, height), "white")
        self.draw = ImageDraw.Draw(self.image)
        self.font_path = str(font_path)
        self.width = width

    def text(self, xy, s: str, size: int = 22, fill=INK, bold: bool = False, anchor: str = "la") -> None:
        font = fonts.load(self.font_path, size)
        self.draw.text(xy, s, font=font, fill=fill, anchor=anchor, stroke_width=1 if bold else 0, stroke_fill=fill)

    def rect(self, box, outline=LINE, width: int = 2, fill=None) -> None:
        self.draw.rectangle(box, outline=outline, width=width, fill=fill)

    def hline(self, y: int, x0: int, x1: int, fill=LINE, width: int = 1) -> None:
        self.draw.line([(x0, y), (x1, y)], fill=fill, width=width)

    def table(self, x: int, y: int, widths: list[int], header: list[str], rows: list[list[str]], size: int = 20) -> int:
        """Draws a ruled table; text columns after the first are right-aligned. Returns the bottom y."""
        row_h = size * 2
        right = x + sum(widths)
        for r, cells in enumerate([header, *rows]):
            top = y + r * row_h
            if r == 0:
                self.draw.rectangle([x, top, right, top + row_h], fill=(236, 238, 241))
            cx = x
            for c, (cell, w) in enumerate(zip(cells, widths, strict=True)):
                if c == 0:
                    self.text((cx + 10, top + row_h // 2), cell, size, bold=r == 0, anchor="lm")
                else:
                    self.text((cx + w - 10, top + row_h // 2), cell, size, bold=r == 0, anchor="rm")
                cx += w
            self.hline(top + row_h, x, right)
        bottom = y + (len(rows) + 1) * row_h
        self.rect([x, y, right, bottom], width=1)
        return bottom

    def footer(self, y: int) -> None:
        self.text((self.width // 2, y), WATERMARK, 16, fill=MUTED, anchor="mm")


def _utility_labels(bill: Bill) -> dict[str, str]:
    if bill.meta.bill_type == "electricity":
        return {"title": "電費通知單", "number": "電號", "address": "用電地址", "usage": "本期用電量"}
    return {"title": "天然氣費繳費通知單", "number": "用戶編號", "address": "用氣地址", "usage": "本期用氣量"}


def _line_item_rows(bill: Bill) -> list[list[str]]:
    rows = []
    for item in bill.meta.line_items:
        qty = f"{fmt_num(item.quantity, _places(item.quantity))} {bill.meta.printed_unit}" if item.quantity else ""
        price = fmt_num(item.unit_price, 2) if item.unit_price else ""
        rows.append([item.description, qty, price, fmt_num(item.amount)])
    return rows


def _render_utility_standard(bill: Bill, font: Path) -> Image.Image:
    f, m = bill.fields, bill.meta
    labels = _utility_labels(bill)
    style = m.date_style
    page = Page(1000, 1414, font)
    page.draw.rectangle([0, 0, 1000, 110], fill=ACCENT[m.bill_type])
    page.text((50, 55), f.vendor_name, 34, fill="white", bold=True, anchor="lm")
    page.text((950, 55), labels["title"], 30, fill="white", anchor="rm")

    info = [
        ("用戶名稱", f.customer_name),
        (labels["number"], f.document_number),
        (labels["address"], f.site_address or ""),
        ("計費期間", f"{fmt_date(f.period_start, style)} ～ {fmt_date(f.period_end, style)}"),
        ("出帳日期", fmt_date(f.issue_date, style)),
    ]
    y = 150
    for key, value in info:
        page.text((60, y), key, 22, fill=MUTED)
        page.text((220, y), value, 22)
        y += 46

    page.rect([50, 400, 480, 560], outline=ACCENT[m.bill_type], width=3)
    page.text((70, 425), labels["usage"], 22, fill=MUTED)
    page.text((460, 510), f"{fmt_num(f.quantity, _places(f.quantity))} {m.printed_unit}", 44, bold=True, anchor="rs")
    page.rect([520, 400, 950, 560], outline=ACCENT[m.bill_type], width=3)
    page.text((540, 425), "應繳總金額", 22, fill=MUTED)
    page.text((930, 510), f"NT$ {fmt_num(f.total_amount)}", 44, bold=True, anchor="rs")

    bottom = page.table(50, 610, [330, 220, 160, 190], ["項目", "用量", "單價", "金額（元）"], _line_item_rows(bill))
    page.text((940, bottom + 30), f"合計 {fmt_num(f.total_amount)} 元", 24, bold=True, anchor="rm")

    due = date.fromisoformat(f.issue_date) + timedelta(days=14)
    page.text((60, bottom + 110), f"繳費期限：{fmt_date(due.isoformat(), style)}", 20, fill=MUTED)
    page.text((60, bottom + 145), "逾期繳納將依規定加收滯納金。本通知單僅供核對，請保存備查。", 18, fill=MUTED)
    page.footer(1370)
    return page.image


def _render_utility_compact(bill: Bill, font: Path) -> Image.Image:
    f, m = bill.fields, bill.meta
    labels = _utility_labels(bill)
    style = m.date_style
    accent = ACCENT[m.bill_type]
    page = Page(1000, 1414, font)
    page.text((50, 60), f.vendor_name, 30, fill=accent, bold=True)
    page.text((50, 110), labels["title"], 24, fill=MUTED)
    page.rect([620, 50, 950, 140], outline=accent)
    page.text((640, 75), labels["number"], 18, fill=MUTED)
    page.text((930, 112), f.document_number, 24, bold=True, anchor="rm")
    page.hline(170, 50, 950, fill=accent, width=3)

    left = [
        ("戶名", f.customer_name),
        ("地址", f.site_address or ""),
        ("期間", f"{fmt_date(f.period_start, style)} 至 {fmt_date(f.period_end, style)}"),
        ("出帳", fmt_date(f.issue_date, style)),
    ]
    y = 200
    for key, value in left:
        page.text((50, y), key, 19, fill=MUTED)
        page.text((110, y), value, 19)
        y += 38

    unit = m.printed_unit
    rows = [
        [
            fmt_num(m.meter_previous or 0),
            fmt_num(m.meter_current or 0, _places(m.meter_current or 0)),
            "1",
            fmt_num(f.quantity, _places(f.quantity)),
        ]
    ]
    page.text((50, 380), f"抄表紀錄（單位：{unit}）", 20, bold=True)
    page.table(50, 410, [220, 220, 100, 210], ["上期指數", "本期指數", "倍數", "計費量"], rows, size=19)

    # Usage history chart: five earlier periods plus the current one, all labelled.
    values = [*m.usage_history, f.quantity]
    top = max(values)
    page.text((50, 560), f"近六期用量（{unit}）", 20, bold=True)
    base_y, bar_w = 820, 110
    for i, value in enumerate(values):
        x = 70 + i * 145
        h = int(200 * value / top)
        color = accent if i == len(values) - 1 else (200, 204, 210)
        page.draw.rectangle([x, base_y - h, x + bar_w, base_y], fill=color)
        page.text((x + bar_w // 2, base_y - h - 8), fmt_num(value), 16, anchor="ms")
        page.text(
            (x + bar_w // 2, base_y + 26),
            "本期" if i == len(values) - 1 else f"前{len(values) - 1 - i}期",
            16,
            fill=MUTED,
            anchor="ms",
        )
    page.hline(base_y, 50, 950)

    y = 880
    for item in m.line_items:
        page.text((60, y), item.description, 21)
        page.text((940, y), fmt_num(item.amount), 21, anchor="ra")
        y += 40
    page.hline(y + 5, 50, 950, fill=accent, width=2)
    page.text((60, y + 25), "本期應繳", 26, bold=True)
    page.text((940, y + 25), f"{fmt_num(f.total_amount)} 元", 30, bold=True, anchor="ra")
    page.footer(1370)
    return page.image


def _render_fuel_receipt(bill: Bill, font: Path) -> Image.Image:
    f, m = bill.fields, bill.meta
    item = m.line_items[0]
    page = Page(620, 1000, font)
    cx = 310
    page.text((cx, 60), f.vendor_name, 28, bold=True, anchor="mm")
    page.text((cx, 110), "電子發票證明聯", 32, bold=True, anchor="mm")
    issue = date.fromisoformat(f.issue_date)
    start_month = issue.month - (1 - issue.month % 2)
    page.text((cx, 160), f"{issue.year - 1911}年{start_month:02d}-{start_month + 1:02d}月", 30, bold=True, anchor="mm")
    page.text((cx, 210), f.document_number, 34, bold=True, anchor="mm")
    page.text(
        (50, 270), f"{fmt_date(f.issue_date, m.date_style)}  {10 + issue.day % 12:02d}:{issue.day * 2 % 60:02d}:31", 20
    )
    page.text((50, 305), f"隨機碼 {issue.toordinal() % 10000:04d}    總計 {fmt_num(f.total_amount)}", 20)
    page.text((50, 340), f"賣方 {80000000 + issue.toordinal() % 9999999}", 20)
    page.text((50, 375), f"買方 {f.customer_name}", 20)
    for i in range(46):  # decorative barcode
        w = 2 + (i * 7 + issue.day) % 4
        page.draw.rectangle([50 + i * 11, 420, 50 + i * 11 + w, 480], fill=INK)
    page.hline(510, 40, 580)
    page.text((50, 540), "品名", 20, fill=MUTED)
    page.text((570, 540), "金額", 20, fill=MUTED, anchor="ra")
    page.text((50, 580), f"{item.description}", 24, bold=True)
    page.text((570, 580), fmt_num(item.amount), 24, anchor="ra")
    page.text((70, 620), f"{fmt_num(item.quantity, 2)} {m.printed_unit} × {fmt_num(item.unit_price, 1)}", 22)
    page.hline(670, 40, 580)
    page.text((50, 700), "總計", 26, bold=True)
    page.text((570, 700), f"NT$ {fmt_num(f.total_amount)}", 26, bold=True, anchor="ra")
    page.text((50, 760), "站址：合成市範例區加油路 1 號", 18, fill=MUTED)
    page.text((50, 790), "退貨請持本證明聯辦理", 18, fill=MUTED)
    page.footer(960)
    return page.image


def _render_fuel_statement(bill: Bill, font: Path) -> Image.Image:
    f, m = bill.fields, bill.meta
    style = m.date_style
    accent = ACCENT["fuel"]
    page = Page(1000, 1414, font)
    page.text((50, 60), f.vendor_name, 30, fill=accent, bold=True)
    page.text((950, 60), "車隊加油月結對帳單", 28, bold=True, anchor="ra")
    page.hline(115, 50, 950, fill=accent, width=3)
    info = [
        ("客戶名稱", f.customer_name),
        ("帳單地址", f.site_address or ""),
        ("對帳期間", f"{fmt_date(f.period_start, style)} – {fmt_date(f.period_end, style)}"),
        ("對帳單號", f.document_number),
        ("製表日期", fmt_date(f.issue_date, style)),
    ]
    y = 145
    for key, value in info:
        page.text((60, y), key, 21, fill=MUTED)
        page.text((200, y), value, 21)
        y += 42
    unit = m.printed_unit
    product = f.activity_type
    rows = [
        [
            fmt_date(fill.date, style),
            fill.plate,
            product,
            fmt_num(fill.liters, 2),
            fmt_num(fill.unit_price, 1),
            fmt_num(fill.amount),
        ]
        for fill in m.fills
    ]
    rows.append(["合計", "", "", fmt_num(f.quantity, 2), "", fmt_num(f.total_amount)])
    bottom = page.table(
        50, 380, [200, 140, 100, 180, 140, 140], ["日期", "車號", "油品", f"數量（{unit}）", "單價", "金額（元）"], rows
    )
    page.text((60, bottom + 50), f"本期應付金額：NT$ {fmt_num(f.total_amount)}（含稅）", 24, bold=True)
    page.text((60, bottom + 95), "如有疑問請於收到對帳單 7 日內來電洽詢。", 18, fill=MUTED)
    page.footer(1370)
    return page.image


RENDERERS = {
    ("electricity", "standard"): _render_utility_standard,
    ("electricity", "compact"): _render_utility_compact,
    ("gas", "standard"): _render_utility_standard,
    ("gas", "compact"): _render_utility_compact,
    ("fuel", "receipt"): _render_fuel_receipt,
    ("fuel", "statement"): _render_fuel_statement,
}


def render(bill: Bill, font: Path) -> Image.Image:
    return RENDERERS[(bill.meta.bill_type, bill.meta.layout)](bill, font)
