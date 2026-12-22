"""Excel report in the same layout as 1P_Dial_Test_Reports.xlsx:
Summary sheet + one sheet per test point with
Dosage / Initial / Final / Difference / %Error blocks (Excel formulas kept live).
"""
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from dial_core import (REGISTERS, REG_DOSAGE, DOSAGE_LABELS, is_num,
                       checked_regs, meter_verdict)

REG_COLS = [get_column_letter(5 + i) for i in range(len(REGISTERS))]   # E..P
LAST_COL = REG_COLS[-1]
RES_COL = get_column_letter(5 + len(REGISTERS))        # Result column, right after the registers
DOSAGE_CELL = {"kwh": "B", "kvah": "D", "kvarh": "E", "md_kw": "F", "md_kva": "G"}

THIN = Side(style="thin")
MED = Side(style="medium")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
F_HDR = PatternFill("solid", fgColor="DDEBF7")
F_LBL = PatternFill("solid", fgColor="FCE4D6")
F_DOSE = PatternFill("solid", fgColor="92D050")
F_PASS = PatternFill("solid", fgColor="C6EFCE")
F_FAIL = PatternFill("solid", fgColor="FFC7CE")
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
B12 = Font(name="Calibri", size=12, bold=True)
N11 = Font(name="Calibri", size=11)


def _cell(ws, ref, value, font=N11, fill=None, fmt=None, border=BOX):
    c = ws[ref]
    c.value = value
    c.font = font
    c.alignment = CENTER
    if border:
        c.border = border
    if fill:
        c.fill = fill
    if fmt:
        c.number_format = fmt
    return c


def _safe_title(name, used):
    t = "".join("_" if ch in '[]:*?/\\' else ch for ch in name)[:31]
    base, i = t, 2
    while t in used:
        t = f"{base[:28]}_{i}"
        i += 1
    used.add(t)
    return t


def _block_header(ws, row, label, n):
    ws.merge_cells(f"A{row}:A{row + n}")
    _cell(ws, f"A{row}", label, B12, F_LBL)
    _cell(ws, f"B{row}", "PCB Serial No.", B12, F_HDR)
    _cell(ws, f"C{row}", "Meter Serial No.", B12, F_HDR)
    _cell(ws, f"D{row}", "Mode", B12, F_HDR)
    for col, reg in zip(REG_COLS, REGISTERS):
        _cell(ws, f"{col}{row}", reg[2], B12, F_HDR)
    ws.row_dimensions[row].height = 48


def _tp_sheet(wb, title, session, tp, res, meters):
    ws = wb.create_sheet(title)
    n = len(meters)

    # header + dosage
    ws.merge_cells(f"A2:{LAST_COL}2")
    _cell(ws, "A2", tp["header"] + (" (EARLY READ)" if res.early else ""),
          Font(name="Calibri", size=16, bold=True), border=None)
    ws.row_dimensions[2].height = 26
    ws.merge_cells("A3:A4")
    _cell(ws, "A3", "Dosage", B12, F_LBL)
    for key, col in DOSAGE_CELL.items():
        _cell(ws, f"{col}3", DOSAGE_LABELS[key], B12, F_HDR)   # the report headers have no "(L)"
        dose = (res.dosage or tp["dosage"]).get(key)      # reference values of this run
        _cell(ws, f"{col}4", dose if is_num(dose) else "NA", B12,
              F_DOSE if key == "kwh" else None, "0.0000")
    _cell(ws, "J3", "From", B12, F_HDR)
    _cell(ws, "K3", "To", B12, F_HDR)
    _cell(ws, "J4", res.t_from, N11, F_DOSE, "dd-mm-yy hh:mm")
    _cell(ws, "K4", res.t_to, N11, F_DOSE, "dd-mm-yy hh:mm")
    _cell(ws, "L3", "Limit ±%", B12, F_HDR)
    _cell(ws, "L4", session.limit("default"), N11, None, "0.00")
    dip = session.dip                  # DIP read from the meter at the COM port check, same for all test points
    _cell(ws, "M3", "DIP (min)", B12, F_HDR)
    _cell(ws, "M4", dip if dip else "NA", N11, F_DOSE, "0.##")

    r_ini = 6
    r_fin = r_ini + n + 2
    r_dif = r_fin + n + 2
    r_err = r_dif + n + 2

    for row0, label in ((r_ini, "Initial Reading"), (r_fin, "Final Reading"),
                        (r_dif, "Difference Reading"), (r_err, "%Error")):
        _block_header(ws, row0, label, n)

    _cell(ws, f"{RES_COL}{r_err}", "Result", B12, F_HDR)

    for i, m in enumerate(meters):
        ri, rf, rd, re_ = r_ini + 1 + i, r_fin + 1 + i, r_dif + 1 + i, r_err + 1 + i
        ini = res.initial.get(m.serial, {})
        fin = res.final.get(m.serial, {})
        chk = checked_regs(tp, m.mode)
        for r in (ri, rf, rd, re_):
            _cell(ws, f"B{r}", m.serial or "NA")                  # PCB serial number
            _cell(ws, f"C{r}", m.meter_serial or "NA")            # meter serial number
            _cell(ws, f"D{r}", m.mode, Font(name="Calibri", size=11, bold=True))
        for col, reg in zip(REG_COLS, REGISTERS):
            k = reg[0]
            vi, vf = ini.get(k), fin.get(k)
            _cell(ws, f"{col}{ri}", vi if is_num(vi) else "NA", fmt="0.0000")
            _cell(ws, f"{col}{rf}", vf if is_num(vf) else "NA", fmt="0.0000")
            both = is_num(vi) and is_num(vf)
            if k.startswith("md_") and not tp.get("md_reset"):     # no MD reset: the final MD is the MD of the test
                both = is_num(vf)
                _cell(ws, f"{col}{rd}", f"={col}{rf}" if both else "NA", fmt="0.0000")
            else:
                _cell(ws, f"{col}{rd}", f"={col}{rf}-{col}{ri}" if both else "NA", fmt="0.0000")
            if k in chk and both:
                d = DOSAGE_CELL[REG_DOSAGE[k]]      # MD too: expected = dosage cell F4 / G4 (kWh*60/DIP)
                _cell(ws, f"{col}{re_}", f"=IF(ISNUMBER(${d}$4),({col}{rd}-${d}$4)/${d}$4*100,\"NA\")", fmt="0.00")
            else:
                _cell(ws, f"{col}{re_}", "NA")
        ok, failed = meter_verdict(session, tp, res, m)
        _cell(ws, f"{RES_COL}{re_}", "PASS" if ok else "FAIL", B12, F_PASS if ok else F_FAIL)

    # live colouring of %error cells
    rng = f"{REG_COLS[0]}{r_err + 1}:{LAST_COL}{r_err + n}"
    first = f"{REG_COLS[0]}{r_err + 1}"
    lim = session.limit("default")
    ws.conditional_formatting.add(rng, FormulaRule(
        formula=[f"AND(ISNUMBER({first}),ABS({first})>{lim})"], fill=F_FAIL))
    ws.conditional_formatting.add(rng, FormulaRule(
        formula=[f"AND(ISNUMBER({first}),ABS({first})<={lim})"], fill=F_PASS))

    ws.column_dimensions["A"].width = 12
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 18
    ws.column_dimensions["D"].width = 9
    for col in REG_COLS:
        ws.column_dimensions[col].width = 13
    ws.column_dimensions["J"].width = 16
    ws.column_dimensions["K"].width = 16
    ws.column_dimensions[RES_COL].width = 9
    ws.freeze_panes = "E3"
    return ws, r_err


def _print_setup(ws):
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def write_report(session, path):
    wb = Workbook()
    summ = wb.active
    summ.title = "Summary"
    meters = session.test_meters()
    used = {"Summary"}
    done = [(i, tp) for i, tp in enumerate(session.test_points)
            if i in session.results and session.results[i].status == "Done"]

    # per test point sheets
    refs = {}
    for i, tp in done:
        title = _safe_title(tp["name"], used)
        _, r_err = _tp_sheet(wb, title, session, tp, session.results[i], meters)
        refs[i] = (title, r_err)

    # summary
    ncol = 3 + len(done) + 2
    last = get_column_letter(ncol)
    summ.merge_cells(f"A1:{last}1")
    _cell(summ, "A1", f"{session.bench_type} Dial Test Report", Font(name="Calibri", size=16, bold=True), border=None)
    info = (f"Bench: {session.bench}    Operator: {session.operator}    "
            f"Date: {session.started:%d-%m-%Y %H:%M}    Limit: ±{session.limit('default')}%")
    summ.merge_cells(f"A2:{last}2")
    _cell(summ, "A2", info, N11, border=None)

    hr = 4
    _cell(summ, f"A{hr}", "PCB Serial No.", B12, F_HDR)
    _cell(summ, f"B{hr}", "Meter Serial No.", B12, F_HDR)
    _cell(summ, f"C{hr}", "Mode", B12, F_HDR)
    for j, (i, tp) in enumerate(done):
        _cell(summ, f"{get_column_letter(4 + j)}{hr}", f"{tp['name']}\nkWh %Error", B12, F_HDR)
    c_over = get_column_letter(4 + len(done))
    c_fail = get_column_letter(5 + len(done))
    _cell(summ, f"{c_over}{hr}", "Overall", B12, F_HDR)
    _cell(summ, f"{c_fail}{hr}", "Failed registers", B12, F_HDR)
    summ.row_dimensions[hr].height = 48

    for r, m in enumerate(meters, start=hr + 1):
        _cell(summ, f"A{r}", m.serial or "NA")
        _cell(summ, f"B{r}", m.meter_serial or "NA")
        _cell(summ, f"C{r}", m.mode)
        all_ok, fails = True, []
        for j, (i, tp) in enumerate(done):
            title, r_err = refs[i]
            mrow = r_err + 1 + meters.index(m)
            kreg = next((k for k in checked_regs(tp, m.mode) if k.startswith("kwh")), None)
            col = REG_COLS[[x[0] for x in REGISTERS].index(kreg)] if kreg else None
            ok, failed = meter_verdict(session, tp, session.results[i], m)
            if ok is False:
                all_ok = False
                short = {x[0]: x[1] for x in REGISTERS}
                fails.append(f"{tp['name']}: " + ", ".join(short.get(f, f) for f in failed))
            c = f"{get_column_letter(4 + j)}{r}"
            if col and m.serial in session.results[i].final and m.serial not in session.results[i].read_errors:
                _cell(summ, c, f"='{title}'!{col}{mrow}", fmt="0.00",
                      fill=F_PASS if ok else F_FAIL)
            else:
                _cell(summ, c, "NA", fill=F_FAIL if ok is False else None)
        _cell(summ, f"{c_over}{r}", "PASS" if all_ok else "FAIL", B12, F_PASS if all_ok else F_FAIL)
        _cell(summ, f"{c_fail}{r}", "\n".join(fails) or "—")

    summ.column_dimensions["A"].width = 20
    summ.column_dimensions["B"].width = 18
    summ.column_dimensions["C"].width = 10
    for j in range(len(done)):
        summ.column_dimensions[get_column_letter(4 + j)].width = 16
    summ.column_dimensions[c_over].width = 10
    summ.column_dimensions[c_fail].width = 45
    summ.freeze_panes = f"D{hr + 1}"

    for ws in wb.worksheets:
        _print_setup(ws)
    wb.save(path)
    return path
