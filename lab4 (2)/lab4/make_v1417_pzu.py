#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_v1417_pzu.py — сборка V1417.PZU: двухадресные команды SUB (вариант 14)
и BIT (вариант 17) для кросс-системы GR1804 (комплект К1804), ЭВМ с системой
команд СМ-3.

Задание («Задание ЭВМ ПУ.pdf», столбец «2-адр»):
    вариант 14 — SUB, способы адресации 0,6 и 3,5;
    вариант 17 — BIT, способы адресации 2,6 и 1,5.

Микропрограмма реализует обе команды в одном ПЗУ на 512 микрокоманд и
поддерживает все восемь способов адресации СМ-3 (0..7), поэтому требуемые
пары 0,6 / 3,5 и 2,6 / 1,5 покрываются полностью — в любой комбинации
«источник / приёмник».

Формат команды (16 разрядов, старшие разряды 15..12 — код операции):
    SUB  1110 Ms Rs Md Rd   (код 16₈): (Md) ← (Md) − (Ms)
    BIT  0011 Ms Rs Md Rd   (код 03₈): (Ms) & (Md) — только признаки, без записи

Способы адресации СМ-3:
    0  R          операнд в регистре R
    1  (R)        операнд по адресу из R
    2  (R)+       операнд по адресу из R, затем R ← R + 1
    3  @(R)+      адрес операнда — слово памяти по адресу из R, затем R ← R + 1
    4  −(R)       R ← R − 1, затем операнд по адресу из R
    5  @−(R)      R ← R − 1, адрес операнда — слово памяти по адресу из R
    6  X(R)       адрес = R + X, где X — следующее слово команды
    7  @X(R)      адрес = память[R + X], где X — следующее слово команды

Регистры:
    R7  — программный счётчик (PC)
    R10 — слово команды (WORD)
    R11 — операнд-источник (SRC)
    R12 — операнд-приёмник (DST) / результат
    R13 — исполнительный адрес (EA)
    R14 — адрес записи результата (WEA)
    R15 — временный (TMP)
    R0..R6 — константы-маски для разбора полей команды

Пользовательские регистры данных — R0..R6 (они же операнды команд).

Выходные файлы: V1417.PZU, V1417.LST, SUB14.DOC, BIT17.DOC (CP866).
"""

import os

import sim_gr1804 as sim

HERE = os.path.dirname(os.path.abspath(__file__))

PC, WORD, SRC, DST, EA, WEA, TMP, FLG = 7, 0o10, 0o11, 0o12, 0o13, 0o14, 0o15, 0o1

# Маски разбираемых разрядов слова команды (поле M1)
M_S4, M_S2, M_S1 = 0o4000, 0o2000, 0o1000    # разряды 11, 10, 9 поля Ms
M_D4, M_D2, M_D1 = 0o40, 0o20, 0o10          # разряды  5,  4, 3 поля Md
M_OP = 0o100000                              # разряд 15 — код операции

SEL_RS = 0o36     # M5/M6 = RK[8:6] — номер регистра Rs (поле команды)
SEL_RD = 0o26     # M5/M6 = RK[2:0] — номер регистра Rd (поле команды)
SEL_RD_REG = 0o12  # M6 = R2 — регистр R2 (маска/служебный)


# --------------------------------------------------------------- ассемблер

class Asm:
    FIELDS = ["M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M9", "M10",
              "M11", "M12", "M13", "M14", "M15"]

    def __init__(self):
        self.items = []
        self.labels = {}

    def label(self, name):
        self.labels[name] = len(self.items)

    def emit(self, m1=0, m2=0, m3=0, m4=0o16, m5=0, m6=0, m7=0, m8=0, m9=0,
             m10=0, m11=1, m12=0, m13=0, m14=0, m15=0, text=""):
        self.items.append((dict(M1=m1, M2=m2, M3=m3, M4=m4, M5=m5, M6=m6,
                                M7=m7, M8=m8, M9=m9, M10=m10, M11=m11,
                                M12=m12, M13=m13, M14=m14, M15=m15), text))
        return len(self.items) - 1

    def resolve(self):
        out = {}
        for addr, (f, text) in enumerate(self.items):
            g = dict(f)
            if isinstance(g["M1"], str):
                g["M1"] = self.labels[g["M1"]]
            out[addr] = (tuple(g[n] for n in self.FIELDS), text)
        return out


# --------------------------------------------------------------- примитивы

def const_to_reg(a, reg, value, text=""):
    a.emit(m1=value, m6=reg, m9=7, m10=0, m11=3, m12=2,
           text=text or "R%o ← %o" % (reg, value))


def copy(a, a_sel, dst, text=""):
    """R<dst> ← R[A]."""
    a.emit(m5=a_sel, m6=dst, m9=4, m10=0, m11=3, text=text)


def mar(a, a_sel, text=""):
    """MAR ← R[A]."""
    a.emit(m5=a_sel, m9=4, m10=0, m11=1, m14=2, text=text)


def mar_reg(a, reg, text=""):
    a.emit(m5=reg, m9=4, m10=0, m11=1, m14=2, text=text)


def rd_mem(a, text="чтение ОЗУ: BI ← M[MAR], RDI ← BI"):
    a.emit(m11=1, m12=4, m15=1, text=text)


def wr_mem(a, text="запись ОЗУ: M[MAR] ← RDO"):
    a.emit(m11=1, m15=2, text=text)


def reg_bi(a, reg, text=""):
    a.emit(m6=reg, m9=7, m10=0, m11=3, m12=0, text=text)


def rdo_from(a, reg, text=""):
    """RDO ← R<reg>."""
    a.emit(m5=reg, m9=4, m10=0, m11=1, m14=1, text=text)


def inc(a, sel, text):
    a.emit(m5=sel, m6=sel, m9=4, m10=0, m8=1, m11=3, text=text)


def dec(a, sel, text):
    """R[sel] ← R[sel] − 1 (S − R − 1 + C0 при C0 = 0)."""
    a.emit(m5=sel, m6=sel, m9=4, m10=1, m8=0, m11=3, m13=1, text=text)


def ea_add(a, sel, text):
    """R13 ← R[sel] + RDI."""
    a.emit(m5=sel, m6=EA, m9=5, m10=0, m8=0, m11=3, m12=0, text=text)


def test_word(a, mask, text):
    """F = M1(маска) & WORD; PSW ← признаки; в регистры не пишем."""
    a.emit(m1=mask, m5=WORD, m9=5, m10=4, m11=1, m12=2, m13=1, text=text)


def cjp(a, label, invert, text):
    a.emit(m1=label, m2=1 if invert else 0, m3=2, m4=3, m11=1, text=text)


def cjp_n(a, label, text):
    a.emit(m1=label, m2=0, m3=3, m4=3, m11=1, text=text)


def jp(a, label, text):
    a.emit(m1=label, m4=0o17, m11=1, text=text)


# --------------------------------------------------------------- выборка

def fetch_operand(a, tag, sel, is_src):
    """Выборка операнда для всех 8 способов адресации.

    is_src=True  — источник: значение в R11;
    is_src=False — приёмник: значение в R12, адрес записи в R14.
    """
    val = SRC if is_src else DST
    b4, b2, b1 = (M_S4, M_S2, M_S1) if is_src else (M_D4, M_D2, M_D1)
    who = "Ms (источник)" if is_src else "Md (приёмник)"

    test_word(a, b4, "F = WORD & маска веса 4 поля %s" % who)
    cjp(a, tag + "_B4", True, "CJP при Z=0 — разряд веса 4 равен 1")
    test_word(a, b2, "F = WORD & маска веса 2")
    cjp(a, tag + "_B2", True, "CJP при Z=0 — разряд веса 2 равен 1")
    test_word(a, b1, "F = WORD & маска веса 1")
    cjp(a, tag + "_M1", True, "CJP при Z=0 → способ 1")
    jp(a, tag + "_M0", "JP → способ 0")

    a.label(tag + "_B2")
    test_word(a, b1, "F = WORD & маска веса 1")
    cjp(a, tag + "_M3", True, "CJP при Z=0 → способ 3")
    jp(a, tag + "_M2", "JP → способ 2")

    a.label(tag + "_B4")
    test_word(a, b2, "F = WORD & маска веса 2")
    cjp(a, tag + "_B42", True, "CJP при Z=0")
    test_word(a, b1, "F = WORD & маска веса 1")
    cjp(a, tag + "_M5", True, "CJP при Z=0 → способ 5")
    jp(a, tag + "_M4", "JP → способ 4")

    a.label(tag + "_B42")
    test_word(a, b1, "F = WORD & маска веса 1")
    cjp(a, tag + "_M7", True, "CJP при Z=0 → способ 7")
    jp(a, tag + "_M6", "JP → способ 6")

    # 0: R
    a.label(tag + "_M0")
    copy(a, sel, val, "способ 0: R%o ← R[Rs/Rd] — операнд в регистре" % val)
    jp(a, tag + "_DONE", "JP — операнд готов")

    # 1: (R)
    a.label(tag + "_M1")
    mar(a, sel, "способ 1: MAR ← R[Rs/Rd]")
    rd_mem(a, "чтение операнда")
    reg_bi(a, val, "R%o ← BI — операнд (R)" % val)
    if not is_src:
        copy(a, sel, WEA, "R14 ← R[Rd] — адрес записи")
    jp(a, tag + "_DONE", "JP — операнд готов")

    # 2: (R)+
    a.label(tag + "_M2")
    mar(a, sel, "способ 2: MAR ← R[Rs/Rd]")
    rd_mem(a, "чтение операнда")
    reg_bi(a, val, "R%o ← BI — операнд (R)+" % val)
    if not is_src:
        copy(a, sel, WEA, "R14 ← R[Rd] — адрес записи")
    inc(a, sel, "R[Rs/Rd] ← R[Rs/Rd] + 1")
    jp(a, tag + "_DONE", "JP — операнд готов")

    # 3: @(R)+
    a.label(tag + "_M3")
    mar(a, sel, "способ 3: MAR ← R[Rs/Rd] — чтение указателя")
    rd_mem(a, "чтение указателя")
    reg_bi(a, EA, "R13 ← BI — адрес операнда")
    inc(a, sel, "R[Rs/Rd] ← R[Rs/Rd] + 1")
    mar_reg(a, EA, "MAR ← R13")
    rd_mem(a, "чтение операнда")
    reg_bi(a, val, "R%o ← BI — операнд @(R)+" % val)
    if not is_src:
        copy(a, EA, WEA, "R14 ← R13 — адрес записи")
    jp(a, tag + "_DONE", "JP — операнд готов")

    # 4: −(R)
    a.label(tag + "_M4")
    dec(a, sel, "способ 4: R[Rs/Rd] ← R[Rs/Rd] − 1")
    mar(a, sel, "MAR ← R[Rs/Rd]")
    rd_mem(a, "чтение операнда")
    reg_bi(a, val, "R%o ← BI — операнд −(R)" % val)
    if not is_src:
        copy(a, sel, WEA, "R14 ← R[Rd] — адрес записи")
    jp(a, tag + "_DONE", "JP — операнд готов")

    # 5: @−(R)
    a.label(tag + "_M5")
    dec(a, sel, "способ 5: R[Rs/Rd] ← R[Rs/Rd] − 1")
    mar(a, sel, "MAR ← R[Rs/Rd] — чтение указателя")
    rd_mem(a, "чтение указателя")
    reg_bi(a, EA, "R13 ← BI — адрес операнда")
    mar_reg(a, EA, "MAR ← R13")
    rd_mem(a, "чтение операнда")
    reg_bi(a, val, "R%o ← BI — операнд @−(R)" % val)
    if not is_src:
        copy(a, EA, WEA, "R14 ← R13 — адрес записи")
    jp(a, tag + "_DONE", "JP — операнд готов")

    # 6: X(R)
    a.label(tag + "_M6")
    mar_reg(a, PC, "способ 6: MAR ← PC — чтение индекса X")
    rd_mem(a, "чтение индекса X")
    inc(a, PC, "PC ← PC + 1")
    ea_add(a, sel, "R13 ← R[Rs/Rd] + X — исполнительный адрес")
    mar_reg(a, EA, "MAR ← R13")
    rd_mem(a, "чтение операнда")
    reg_bi(a, val, "R%o ← BI — операнд X(R)" % val)
    if not is_src:
        copy(a, EA, WEA, "R14 ← R13 — адрес записи")
    jp(a, tag + "_DONE", "JP — операнд готов")

    # 7: @X(R)
    a.label(tag + "_M7")
    mar_reg(a, PC, "способ 7: MAR ← PC — чтение индекса X")
    rd_mem(a, "чтение индекса X")
    inc(a, PC, "PC ← PC + 1")
    ea_add(a, sel, "R13 ← R[Rs/Rd] + X")
    mar_reg(a, EA, "MAR ← R13 — чтение указателя")
    rd_mem(a, "чтение указателя")
    reg_bi(a, EA, "R13 ← BI — адрес операнда")
    mar_reg(a, EA, "MAR ← R13")
    rd_mem(a, "чтение операнда")
    reg_bi(a, val, "R%o ← BI — операнд @X(R)" % val)
    if not is_src:
        copy(a, EA, WEA, "R14 ← R13 — адрес записи")
    jp(a, tag + "_DONE", "JP — операнд готов")

    a.label(tag + "_DONE")


def save_psw(a):
    """R1 ← PSW — сохранить признаки (R1 вне служебного набора)."""
    a.emit(m6=FLG, m9=7, m10=0, m11=3, m12=3, text="R1 ← PSW — сохранение признаков")


def restore_psw(a):
    """PSW ← R1 — вернуть признаки после разбора полей."""
    a.emit(m5=FLG, m9=4, m10=0, m11=1, m13=3,
           text="PSW ← R1 — восстановление признаков")


def writeback(a, tag):
    """Запись результата: в регистр Rd (способ 0) либо в память по R14."""
    test_word(a, M_D4, "F = WORD & 40₈ — старший разряд поля Md")
    cjp(a, tag, True, "CJP при Z=0 → запись в память")
    test_word(a, M_D2, "F = WORD & 20₈")
    cjp(a, tag, True, "CJP при Z=0 → запись в память")
    test_word(a, M_D1, "F = WORD & 10₈")
    cjp(a, tag, True, "CJP при Z=0 → запись в память")
    a.emit(m5=DST, m6=SEL_RD, m9=4, m10=0, m11=3,
           text="способ 0: R[Rd] ← R12 — результат в регистр")
    restore_psw(a)
    jp(a, "FETCH", "JP FETCH — следующая команда")

    a.label(tag)
    mar_reg(a, WEA, "MAR ← R14 — адрес записи результата")
    rdo_from(a, DST, "RDO ← результат")
    wr_mem(a, "запись результата в ОЗУ")
    restore_psw(a)
    jp(a, "FETCH", "JP FETCH — следующая команда")


def build():
    a = Asm()

    a.label("FETCH")
    mar_reg(a, PC, "MAR ← PC — адрес слова команды")
    a.emit(m11=1, m12=4, m15=1,
           text="чтение слова команды: BI ← M[PC]; RDI ← BI")
    a.emit(m6=WORD, m9=7, m10=0, m11=3, m12=7,
           text="R10 ← RDI (слово команды); RK ← BI (регистр команд)")
    inc(a, PC, "PC ← PC + 1")

    test_word(a, M_OP, "F = WORD & 100000₈ — старший разряд слова")
    cjp_n(a, "IS_SUB", "CJP IS_SUB при N=1 (код 16₈ — SUB)")

    # ---------------- BIT (вариант 17)
    a.label("IS_BIT")
    fetch_operand(a, "GS", SEL_RS, True)
    fetch_operand(a, "GD", SEL_RD, False)
    a.emit(m5=SRC, m6=DST, m9=1, m10=4, m11=1, m13=1,
           text="F = SRC & DST; PSW ← признаки; операнды не меняются")
    jp(a, "FETCH", "JP FETCH — следующая команда")

    # ---------------- SUB (вариант 14)
    a.label("IS_SUB")
    fetch_operand(a, "ZS", SEL_RS, True)
    fetch_operand(a, "ZD", SEL_RD, False)
    a.emit(m5=SRC, m6=DST, m9=1, m10=1, m8=1, m11=3, m12=0, m13=1,
           text="F = S − R − 1 + C0 = DST − SRC; R12 ← F; PSW ← признаки")
    save_psw(a)
    writeback(a, "WB_MEM")
    return a


# --------------------------------------------------------------- вывод

def make_list(cells):
    lines = ["                     Л И С Т И Н Г   М И К Р О П Р О Г Р А М М Ы",
             "",
             "Адрес     M1  M2  M3  M4  M5  M6  M7  M8  M9 M10 M11 M12 M13 M14 M15"]
    for addr in sorted(cells):
        v = cells[addr]
        lines.append("%5o  %5o %3o %3o %3o %3o %3o %3o %3o %3o %3o %3o %3o %3o %3o %3o"
                     % ((addr,) + tuple(v)))
    return "\r\n".join(lines) + "\r\n"


def make_protocol(model, title, word, regs0, mem0):
    """Протокол прогона одной команды: потактовый след + итоговые регистры."""
    out = [title, "",
           "Слово команды : %06o" % word,
           "Начальные регистры: " +
           ", ".join("%s=%o" % (k, v) for k, v in sorted(regs0.items()) if v),
           "Начальная память  : " +
           ", ".join("M[%o]=%o" % (k, v) for k, v in sorted(mem0.items())),
           "", ""]
    out.append("Такт  Адрес  M4(БМУ)  Микрокоманда (M1..M15)          R10     R11     R12     PSW")
    for i, (before, f, takt, nxt, snap) in enumerate(model.trace_stops, 1):
        out.append("%4d  %5o  %6o   %s  %6o  %6o  %6o  %6o"
                   % (takt, before, f["M4"],
                      " ".join("%o" % x for x in tuple(f.values())),
                      model.reg_trace[i - 1].get("R10", 0),
                      model.reg_trace[i - 1].get("R11", 0),
                      model.reg_trace[i - 1].get("R12", 0),
                      model.reg_trace[i - 1].get("PSW", 0)))
    out += ["", "Итоговые регистры: " +
            ", ".join("%s=%o" % (k, model.reg[k]) for k in
                      ("R7", "R10", "R11", "R12", "R13", "R14", "PSW")),
            "Память после выполнения: " +
            ", ".join("M[%o]=%o" % (k, v) for k, v in sorted(model.mem.items())
                      if k >= 0o1000), "",
            "Окончание моделирования"]
    return "\r\n".join(out)


def main():
    a = build()
    prog = a.resolve()
    cells = {addr: v for addr, (v, t) in prog.items()}
    raw = sim.encode_pzu(cells)
    open(os.path.join(HERE, "V1417.PZU"), "wb").write(raw)
    open(os.path.join(HERE, "V1417.LST"), "wb").write(
        make_list(cells).encode("cp866", "replace"))
    print("V1417.PZU: %d байт, %d микрокоманд" % (len(raw), len(cells)))
    print("адреса меток:", {k: "%o" % v for k, v in sorted(a.labels.items())})

    # -------- протоколы прогона
    import test_v1417 as tv

    def run_word(mode_s, mode_d, src, dst, opcode):
        mem, regs0 = tv.setup(mode_s, mode_d, src, dst, opcode)
        m = sim.Machine(cells, rom=512)
        m.reg.update(regs0)
        m.mem.update(mem)
        m.run(0, 0o0, 600, [0o0], watch)
        return m, regs0, mem

    watch = ["R10", "R11", "R12", "R13", "R14", "R7", "PSW"]
    for name, title, args in [
        ("SUB14.DOC", "ПРОТОКОЛ: вариант 14 — SUB 4(R1), @(R2)+   (32 - 4 = 26)",
         (6, 3, 0o4, 0o32, 0o16)),
        ("BIT17.DOC", "ПРОТОКОЛ: вариант 17 — BIT (R1)+, @-(R2)   (252 & 525 = 0)",
         (2, 5, 0o252, 0o525, 0o03)),
    ]:
        m, regs0, mem0 = run_word(*args)
        word = tv.enc(args[0], tv.SRC_REG, args[1], tv.DST_REG, args[4])
        txt = make_protocol(m, title, word, regs0, mem0)
        open(os.path.join(HERE, name), "wb").write(
            txt.replace("\u2088", "8").encode("cp866", "replace"))
        print("%s: R12=%o PSW=%o, тактов %d"
              % (name, m.reg["R12"], m.reg["PSW"], len(m.trace_stops)))
    print("V1417.PZU: %d байт, %d микрокоманд" % (len(raw), len(cells)))
    return cells, a


if __name__ == "__main__":
    main()
