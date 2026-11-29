#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_lab4_pzu.py — сборка микропрограммы ЛР №4 (вариант 3) для GR1804.

Задание (вариант 3 «Выполнение сдвигов и организация циклов»):
  * подсчитать количество единиц в кодах регистров R0 и R1;
  * результат записать в регистр RQ;
  * разряды обрабатывать умножением на маску 0001₂ с последующим
    сдвигом влево;
  * увеличение RQ на единицу оформить отдельной подпрограммой,
    вызываемой командой условного перехода к подпрограмме (CJS);
  * счётчик повторений — регистр R2;
  * цикл организовать командами условных переходов (CJP).

Реализация (16 разрядов):
  маска R3 = 100000₈ = 1000 0000 0000 0000₂ (старший разряд);
  R0 и R1 по 16 раз сдвигаются влево, старший разряд проверяется
  логическим умножением на маску; если он равен 1 — вызов подпрограммы
  RQ ← RQ + 1 на адресе 30₈; счётчик R2 считает 16 повторений.

Выходные файлы: LAB4.PZU, LAB4.LST, LAB4.DOC (кодировка CP866).
"""

import os
import sim_gr1804 as sim

HERE = os.path.dirname(os.path.abspath(__file__))

# ------------------------------------------------------------------ помощь

# имена полей в порядке M1..M15
def u(m1=0, m2=0, m3=0, m4=0o16, m5=0, m6=0, m7=0, m8=0, m9=7, m10=0,
      m11=3, m12=2, m13=0, m14=0, m15=0):
    """Микрокоманда: значения полей в восьмеричной системе.

    Значения по умолчанию — типовое «загрузить константу M1 в регистр M6»:
    M9=7 (D::0), M10=0 (R+S+C0), M12=2 (M1→D), M11=3 (F→B),
    M4=16 (CONT — последовательная выборка).
    """
    return (m1, m2, m3, m4, m5, m6, m7, m8, m9, m10, m11, m12, m13, m14, m15)


def load_const(reg, value):
    """R<reg> ← M1 = value (константа в поле M1)."""
    return u(m1=value, m6=reg)


def clear_q():
    """RQ ← 0."""
    return u(m1=0, m9=7, m10=0, m11=0)


def test_and(dst_reg, mask_reg):
    """F = R<dst> & R<mask>; PSW ← признаки (M13=1), в регистры не пишем."""
    return u(m4=0o16, m5=dst_reg, m6=mask_reg, m9=1, m10=4, m11=1, m12=0,
             m13=1, m3=2)


def cjs(addr, invert=True):
    """Условный переход к подпрограмме: CJS <addr> при Z=0 (invert=True)."""
    return u(m1=addr, m2=1 if invert else 0, m3=2, m4=1, m11=1, m12=0)


def shl_reg(reg):
    """R<reg> ← 2·R<reg> — сдвиг влево, младший разряд заполняется нулём."""
    return u(m5=reg, m6=reg, m9=1, m10=0, m8=0, m11=3, m12=0)


def dec_reg(reg):
    """R<reg> <- R<reg> − 1  (F = S − R − 1 + C0, R = 0, S = B, C0 = 0)."""
    return u(m6=reg, m9=3, m10=1, m8=0, m11=3, m12=0, m13=1)


def cjp(addr, invert=True):
    """Условный переход: CJP <addr> при Z=0 (invert=True)."""
    return u(m1=addr, m2=1 if invert else 0, m3=2, m4=3, m11=1, m12=0)


def jp(addr):
    """Безусловный переход JP <addr> (удержание адреса)."""
    return u(m1=addr, m4=0o17, m11=1, m12=0)


def inc_q():
    """RQ ← RQ + 1 (F = R + S + C0 при R = 0, S = Q, C0 = 1) → Q."""
    return u(m9=2, m10=0, m8=1, m11=0, m12=0)


def crtn():
    """Возврат из подпрограммы (условие всегда истинно: M3=7, M2=1)."""
    return u(m2=1, m3=7, m4=12, m11=1, m12=0)


# ------------------------------------------------------------------ программа

MASK = 0o100000   # старший разряд 16-разрядного слова
COUNT = 0o20      # 16 повторений
SUB = 0o30        # адрес подпрограммы

PROGRAM = [
    (0o00, load_const(0, 0o17),   "R0 ← M1 = 000017₈ = 1111₂ (4 единицы)"),
    (0o01, load_const(1, 0o5),    "R1 ← M1 = 000005₈ = 0101₂ (2 единицы)"),
    (0o02, load_const(3, MASK),   "R3 ← M1 = 100000₈ — маска старшего разряда"),
    (0o03, clear_q(),             "RQ ← 0"),
    (0o04, load_const(2, COUNT),  "R2 ← M1 = 20₈ = 16₁₀ — счётчик повторений"),
    (0o05, test_and(0, 3),        "F = R0 & R3; PSW ← признаки (Z)"),
    (0o06, cjs(SUB),              "CJS 30₈, если Z = 0 (старший разряд R0 = 1)"),
    (0o07, shl_reg(0),            "R0 ← 2·R0 — сдвиг влево, младший разряд «0»"),
    (0o10, dec_reg(2),            "R2 ← R2 − 1"),
    (0o11, cjp(0o05),             "CJP 05₈, если Z = 0 (R2 ≠ 0)"),
    (0o12, load_const(2, COUNT),  "R2 ← 20₈ — перезагрузка счётчика для R1"),
    (0o13, test_and(1, 3),        "F = R1 & R3; PSW ← признаки (Z)"),
    (0o14, cjs(SUB),              "CJS 30₈, если Z = 0 (старший разряд R1 = 1)"),
    (0o15, shl_reg(1),            "R1 ← 2·R1 — сдвиг влево"),
    (0o16, dec_reg(2),            "R2 ← R2 − 1"),
    (0o17, cjp(0o13),             "CJP 13₈, если Z = 0 (R2 ≠ 0)"),
    (0o20, jp(0o20),              "JP 20₈ — останов (удержание адреса)"),
    (SUB,  inc_q(),               "ПП: RQ ← RQ + 1 (R + S + C0 при C0 = 1)"),
    (SUB + 1, crtn(),             "ПП: CRTN — возврат из подпрограммы"),
]


# ------------------------------------------------------------------ вывод

def make_list(cells):
    """Листинг .LST (CP866), как в самой кросс-системе."""
    lines = ["                     Л И С Т И Н Г   М И К Р О П Р О Г Р А М М Ы",
             "",
             "Адрес     M1  M2  M3  M4  M5  M6  M7  M8  M9 M10 M11 M12 M13 M14 M15"]
    for addr in sorted(cells):
        v = cells[addr]
        lines.append("%5o  %5o %3o %3o %3o %3o %3o %3o %3o %3o %3o %3o %3o %3o %3o %3o"
                     % ((addr,) + tuple(v)))
    return "\r\n".join(lines) + "\r\n"


def make_protocol(cells, start, end, ticks, bps, watch, setregs):
    """Протокол .DOC (CP866) — отчёт о прогоне модели."""
    m = sim.Machine(cells, variant=100, rom=256)
    m.reg.update(setregs)
    stops = m.run(start, end, ticks, bps, watch)

    out = []
    out.append("Адрес старта                    : %o" % start)
    out.append("Адрес окончания моделирования   : %o" % end)
    out.append("Количество тактов моделирования : %d" % ticks)
    out.append("Количество точек останова :%d" % len(bps))
    for i, b in enumerate(bps):
        out.append("Адрес %d-ой точки останова : %o" % (i + 1, b))
    snap0 = stops[0][4] if stops else {}
    out.append("  " + "  ".join("%-3s=" % k.rjust(3) + "%6o" % snap0.get(k, 0)
                                for k in watch if k != "PSW")
               + "  PSW =%6o" % snap0.get("PSW", 0))
    out.append("")
    out.append("")
    for before, f, takt, nxt, s in stops:
        if before not in bps:
            continue
        out.append("Addr     M1  M2  M3  M4  M5  M6  M7  M8  M9 M10 M11 M12 M13 M14 M15")
        out.append("%5o" % before + "".join("%4o" % x for x in tuple(f.values())))
        out.append("Адрес следующей микрокоманды :%o  TAKT=%6d" % (nxt, takt))
        out.append("  " + "  ".join("%-3s=" % k.rjust(3) + "%6o" % s.get(k, 0)
                                    for k in watch if k != "PSW")
                   + "  PSW =%6o" % s.get("PSW", 0))
        out.append("")
        out.append("")
    out.append("Окончание моделирования")
    out.append("")
    return "\r\n".join(out)


def main():
    cells = {a: t for a, t, _ in PROGRAM}
    raw = sim.encode_pzu(cells)
    open(os.path.join(HERE, "LAB4.PZU"), "wb").write(raw)
    open(os.path.join(HERE, "LAB4.LST"), "wb").write(
        make_list(cells).encode("cp866", "replace"))

    watch = ["R0", "R1", "R2", "R3", "RQ", "PSW"]
    bps = [0o11, 0o12, 0o20]
    doc = make_protocol(cells, 0, 0o20, 300, bps, watch, {})
    open(os.path.join(HERE, "LAB4.DOC"), "wb").write(doc.encode("cp866", "replace"))

    # ---------------- самопроверка
    m = sim.Machine(cells, variant=100, rom=256)
    stops = m.run(0, 0o20, 300, [0o20], watch)
    final = stops[-1]
    assert final[3] == 0o20, "не дошли до адреса останова 20₈"
    assert m.reg["RQ"] == 6, "RQ = %o, ожидалось 6" % m.reg["RQ"]
    assert m.reg["R0"] == 0 and m.reg["R1"] == 0, "R0/R1 не обнулились"
    assert m.reg["R2"] == 0, "счётчик не обнулился"
    assert m.reg["R3"] == MASK, "маска изменилась"
    print("LAB4.PZU: %d байт, %d микрокоманд" % (len(raw), len(cells)))
    print("Проверка: RQ = %o (6 единиц), R0 = R1 = R2 = 0, R3 = %o, TAKT = %d"
          % (m.reg["RQ"], m.reg["R3"], final[2]))

    # дополнительные тесты на других данных
    for r0, r1, expect in [(0o17, 0o5, 6), (0, 0, 0), (0o177777, 0o177777, 32),
                           (0o125252, 0o17, 12), (0o1, 0o100000, 2)]:
        c = dict(cells)
        c[0] = (r0,) + cells[0][1:]
        c[1] = (r1,) + cells[1][1:]
        mm = sim.Machine(c, variant=100, rom=256)
        mm.run(0, 0o20, 2000, [0o20], watch)
        ok = mm.reg["RQ"] == expect
        print("  R0=%06o R1=%06o -> RQ=%o (ожидалось %o) %s"
              % (r0, r1, mm.reg["RQ"], expect, "OK" if ok else "ОШИБКА"))
        assert ok
    print("Все проверки пройдены.")


if __name__ == "__main__":
    main()
