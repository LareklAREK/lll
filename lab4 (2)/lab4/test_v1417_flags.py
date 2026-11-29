#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_v1417_flags.py — расширенная проверка V1417.PZU: признаки PSW и PC.

Проверяются:
  * SUB: N (знак), Z (нуль), C (заём), V (переполнение) на крайних значениях;
  * BIT: Z отражает результат &, операнды не изменяются, V сбрасывается;
  * корректное продвижение PC с учётом слов-индексов X (способы 6 и 7).
"""

import sys

import sim_gr1804 as sim
import test_v1417 as T


def run(mode_s, mode_d, src, dst, opcode, extra_pc=0):
    cells = T.make_cells()
    mem, regs = T.setup(mode_s, mode_d, src, dst, opcode)
    m = sim.Machine(cells, rom=512)
    m.reg.update(regs)
    m.mem.update(mem)
    m.run(0, T.FETCH, 600, [T.FETCH], ["R7", "PSW"])
    return m


def flags(psw):
    return {"N": (psw >> 3) & 1, "Z": (psw >> 2) & 1,
            "V": (psw >> 1) & 1, "C": psw & 1}


def check_sub_flags():
    """Ожидаемые значения считаются независимо: C16 = перенос, заём = НЕ C16."""
    print("=== SUB: признаки PSW ===")
    pairs = [(0, 0), (1, 0), (1, 1), (0, 1), (0o100000, 0),
             (0o100000, 0o100000), (0o77777, 0), (0, 0o177777),
             (0o77777, 0o177777), (0o157777, 0), (0o177777, 0o177777),
             (0o123456, 0o54321), (0o54321, 0o123456)]
    bad = 0
    for src, dst in pairs:
        m = run(0, 0, src, dst, 0o16)
        got = m.reg["R2"]
        f = flags(m.reg["PSW"])
        # эталон: 16-разрядная арифметика в дополнительном коде
        diff = (dst - src) & 0xFFFF
        sd = dst - 0x10000 if dst & 0x8000 else dst
        ss = src - 0x10000 if src & 0x8000 else src
        exact = sd - ss
        # переполнение: результат не помещается в 16-разрядное доп. представление
        v = 1 if not (-0x8000 <= exact <= 0x7FFF) else 0
        n = (diff >> 15) & 1
        z = 1 if diff == 0 else 0
        borrow = 1 if dst < src else 0
        c = 1 - borrow
        ok = (got == diff and f["N"] == n and f["Z"] == z and
              f["V"] == v and f["C"] == c)
        print("  %6o − %6o = %6o  N=%o Z=%o V=%o C=%o (заём=%o)  %s"
              % (dst, src, got, f["N"], f["Z"], f["V"], f["C"], borrow,
                 "OK" if ok else "ОШИБКА: ожидалось %o N=%o Z=%o V=%o C=%o"
                 % (diff, n, z, v, c)))
        bad += 0 if ok else 1
    return bad


def check_bit_flags():
    print("=== BIT: признаки PSW, сохранность операндов ===")
    pairs = [(0o100, 0o50), (0o777, 0o700), (0, 0o123), (0o125252, 0o1),
             (0o100000, 0o100000), (0o123456, 0o54321), (0o0, 0o177777)]
    bad = 0
    for src, dst in pairs:
        m = run(0, 0, src, dst, 0o03)
        f = flags(m.reg["PSW"])
        res = src & dst
        z = 1 if res == 0 else 0
        n = 1 if (res >> 15) & 1 else 0
        ok = (f["Z"] == z and f["N"] == n and f["V"] == 0 and
              m.reg["R1"] == src and m.reg["R2"] == dst)
        print("  %6o & %6o = %6o: Z=%o N=%o V=%o R1=%o R2=%o  %s"
              % (src, dst, res, f["Z"], f["N"], f["V"],
                 m.reg["R1"], m.reg["R2"], "OK" if ok else "ОШИБКА"))
        bad += 0 if ok else 1
    return bad


def check_pc():
    print("=== PC: продвижение с учётом слов-индексов ===")
    bad = 0
    expect = {(0, 0): 1, (6, 0): 2, (0, 6): 2, (6, 6): 3,
              (7, 7): 3, (3, 2): 1, (5, 4): 1, (1, 1): 1}
    for (ms, md), n in expect.items():
        for op, name in ((0o16, "SUB"), (0o03, "BIT")):
            m = run(ms, md, 0o100, 0o50, op)
            got = m.reg["R7"] - T.CODE
            ok = got == n
            print("  %s Ms=%d Md=%d: PC вырос на %d (ожидалось %d)  %s"
                  % (name, ms, md, got, n, "OK" if ok else "ОШИБКА"))
            bad += 0 if ok else 1
    return bad


if __name__ == "__main__":
    b = check_sub_flags() + check_bit_flags() + check_pc()
    print("\nИТОГО ошибок:", b)
    sys.exit(1 if b else 0)
