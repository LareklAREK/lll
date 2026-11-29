#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_v1417.py — проверка V1417.PZU на модели GR1804.

Перебираются все 64 комбинации способов адресации (8 × 8) для команд SUB
(вариант 14) и BIT (вариант 17), а также крайние случаи флагов.

Каждая команда размещается в ОЗУ по адресу 0 (слово команды), операнды и
слова-индексы — по заранее выбранным адресам. Микропрограмма запускается с
адреса 0 и останавливается на адресе FETCH (7₈) после выполнения команды.
"""

import itertools
import sys

import sim_gr1804 as sim

FETCH = 0o0

# адреса, которые «знает» тест
CODE = 0o1000          # слово команды
X_IDX = 0o1001         # слово индекса X для способа 6/7
SRC_REG = 1            # Rs — регистр источника
DST_REG = 2            # Rd — регистр приёмника (не равен Rs)
A_SRC_MEM = 0o2000     # адрес, на который указывает Rs для способов 1..5
A_DST_MEM = 0o3000     # адрес, на который указывает Rd для способов 1..5
A_SRC_PTR = 0o2100     # адрес указателя для способов 3 и 5
A_DST_PTR = 0o3100


def make_cells():
    return sim.decode_pzu(open("V1417.PZU", "rb").read())


def enc(mode_s, rs, mode_d, rd, opcode):
    """Слово команды: [15:12] opcode, [11:9] Ms, [8:6] Rs, [5:3] Md, [2:0] Rd."""
    return (opcode << 12) | (mode_s << 9) | (rs << 6) | (mode_d << 3) | rd


def setup(mode_s, mode_d, src_val=0o100, dst_val=0o50, opcode=0o16):
    """Подготовить память и регистры для одной команды.

    Слово команды лежит по адресу PC = CODE; слова-индексы X (для способов
    6 и 7) — сразу за ним, в порядке обхода: сначала Ms, затем Md.
    """
    mem = {}
    regs = {f"R{i:o}": 0 for i in range(16)}
    regs["R7"] = CODE
    mem[CODE] = enc(mode_s, SRC_REG, mode_d, DST_REG, opcode)

    nxt = CODE + 1
    x_src = x_dst = 0
    if mode_s in (6, 7):
        x_src = 0o20
        mem[nxt] = x_src
        nxt += 1
    if mode_d in (6, 7):
        x_dst = 0o30
        mem[nxt] = x_dst
        nxt += 1
    regs["R7"] = CODE

    def place(mode, base, ptr, value, x):
        """Разместить операнд/указатель; вернуть начальное значение R."""
        if mode == 0:
            return value
        if mode in (1, 2):
            mem[base] = value
            return base
        if mode == 3:
            mem[ptr] = base
            mem[base] = value
            return ptr
        if mode == 4:
            mem[base] = value
            return base + 1
        if mode == 5:
            mem[ptr] = base
            mem[base] = value
            return ptr + 1
        if mode == 6:
            mem[base] = value
            return base - x
        if mode == 7:
            mem[ptr] = base
            mem[base] = value
            return ptr - x
        raise ValueError(mode)

    regs[f"R{SRC_REG:o}"] = place(mode_s, A_SRC_MEM, A_SRC_PTR, src_val, x_src)
    regs[f"R{DST_REG:o}"] = place(mode_d, A_DST_MEM, A_DST_PTR, dst_val, x_dst)
    return mem, regs


def run_command(mode_s, mode_d, src_val, dst_val, opcode):
    cells = make_cells()
    mem, regs = setup(mode_s, mode_d, src_val, dst_val, opcode)
    m = sim.Machine(cells, rom=512)
    m.reg.update(regs)
    m.mem.update(mem)
    m.run(0, FETCH, 400, [FETCH], ["R1", "R2", "R7", "PSW", "MAR", "RDI"])
    return m


def operand_addr(mode, ptr, base, x):
    return base + x if mode in (6, 7) else base


def check_sub():
    print("=== SUB (вариант 14) ===")
    fails = 0
    total = 0
    for mode_s, mode_d in itertools.product(range(8), repeat=2):
        for src_val, dst_val in [(0o100, 0o50), (0o50, 0o100), (0o777, 0o777)]:
            total += 1
            m = run_command(mode_s, mode_d, src_val, dst_val, 0o16)
            expect = (dst_val - src_val) & 0xFFFF
            # способ 0 — запись в регистр Rd
            if mode_d == 0:
                got = m.reg[f"R{DST_REG:o}"]
            else:
                got = m.mem.get(A_DST_MEM, None)
            ok = got == expect
            # флаги: Z — результат 0, N — знак, C — заём
            z = 1 if expect == 0 else 0
            ok = ok and ((m.reg["PSW"] >> 2) & 1) == z
            if not ok:
                fails += 1
                print("  ПРОВАЛ Ms=%d Md=%d %o-%o: получено %s, ожидалось %o (PSW=%o)"
                      % (mode_s, mode_d, dst_val, src_val,
                         "?" if got is None else "%o" % got, expect,
                         m.reg["PSW"]))
    print("  пройдено %d из %d" % (total - fails, total))
    return fails


def check_bit():
    print("=== BIT (вариант 17) ===")
    fails = 0
    total = 0
    for mode_s, mode_d in itertools.product(range(8), repeat=2):
        for src_val, dst_val in [(0o100, 0o50), (0o777, 0o700), (0o0, 0o123)]:
            total += 1
            m = run_command(mode_s, mode_d, src_val, dst_val, 0o03)
            res = src_val & dst_val
            z = 1 if res == 0 else 0
            ok = ((m.reg["PSW"] >> 2) & 1) == z
            # операнды не должны меняться
            if mode_d == 0:
                ok = ok and m.reg[f"R{DST_REG:o}"] == dst_val
            else:
                ok = ok and m.mem.get(A_DST_MEM) == dst_val
            if mode_s == 0:
                ok = ok and m.reg[f"R{SRC_REG:o}"] == src_val
            else:
                ok = ok and m.mem.get(A_SRC_MEM) == src_val
            if not ok:
                fails += 1
                print("  ПРОВАЛ Ms=%d Md=%d: PSW=%o" % (mode_s, mode_d, m.reg["PSW"]))
    print("  пройдено %d из %d" % (total - fails, total))
    return fails


if __name__ == "__main__":
    f = check_sub() + check_bit()
    print("ИТОГО провалов:", f)
    sys.exit(1 if f else 0)
