#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sim_gr1804.py — программная модель кросс-системы GR1804 (К1804) из этой папки.

Назначение: проверять файлы микропрограмм (.PZU) без запуска DOSBox.
Модель воспроизводит формат .PZU, набор полей M1..M15, АЛУ, сдвигатель,
РСТ (PSW), устройство управления (БМУ) и обмен с ОЗУ.

Формат .PZU (10 байт на микрокоманду, слова little-endian):
    w0 : адрес микрокоманды (десятичный)
    w1 : M1  (16 разрядов, поле констант / адрес перехода)
    w2 : M2 | M3<<2 | M5<<6 | M6<<11
    w3 : M4 | M7<<4 | M8<<6 | M9<<8 | M10<<11 | M13<<14
    w4 : M11 | M12<<3 | M14<<6 | M15<<8

Формат выверен по эталонному файлу LAB4.PZU (вариант 12) из репозитория.

Семантика полей — по HELP1804.PAS (справка самой кросс-системы).

Соглашение об обмене с ОЗУ (поле M15):
    M15 = 0 — обмена нет
    M15 = 1 — чтение:  RDO <- M[MAR]; BI <- M[MAR]; RDI <- M[MAR]
    M15 = 2 — запись:  M[MAR] <- RDO

Запуск:
    python3 sim_gr1804.py --list LAB4.PZU
    python3 sim_gr1804.py --run LAB4.PZU --rom 256 --start 0 --end 16 \
            --ticks 400 --bp 16 --regs R0,R1,R2,R3,RQ,PSW
"""

import argparse
import sys

# ---------------------------------------------------------------- поля

# (имя, ширина в разрядах) — M1 отдельно
FIELDS = [("M2", 2), ("M3", 4), ("M4", 4), ("M5", 5), ("M6", 5), ("M7", 2),
          ("M8", 2), ("M9", 3), ("M10", 3), ("M11", 3), ("M12", 3),
          ("M13", 2), ("M14", 2), ("M15", 8)]

# порядок хранения в словах w2..w4: (смещение в слове, номер слова)
LAYOUT = {"M2": (0, 2), "M3": (2, 2), "M5": (6, 2), "M6": (11, 2),
          "M4": (0, 3), "M7": (4, 3), "M8": (6, 3), "M9": (8, 3),
          "M10": (11, 3), "M13": (14, 3),
          "M11": (0, 4), "M12": (3, 4), "M14": (6, 4), "M15": (8, 4)}

NAMES = ["M1"] + [n for n, _ in FIELDS]
WIDTH = dict(FIELDS)
WIDTH["M1"] = 16


def decode_pzu(raw):
    """bytes -> {адрес: (M1, M2, ..., M15)}"""
    if len(raw) % 10:
        raise ValueError("размер .PZU должен быть кратен 10 байтам")
    cells = {}
    for off in range(0, len(raw), 10):
        w = [raw[off + 2 * i] | (raw[off + 2 * i + 1] << 8) for i in range(5)]
        f = {"M1": w[1]}
        for name, (sh, wi) in LAYOUT.items():
            f[name] = (w[wi] >> sh) & ((1 << WIDTH[name]) - 1)
        cells[w[0]] = tuple(f[n] for n in NAMES)
    return cells


def encode_pzu(cells):
    """{адрес: (M1..M15)} -> bytes"""
    out = bytearray()
    for addr in sorted(cells):
        v = dict(zip(NAMES, cells[addr]))
        w = [0] * 5
        w[0] = addr
        w[1] = v["M1"]
        for name, (sh, wi) in LAYOUT.items():
            w[wi] |= (v[name] & ((1 << WIDTH[name]) - 1)) << sh
        for x in w:
            out += bytes((x & 0xFF, (x >> 8) & 0xFF))
    return bytes(out)


# ---------------------------------------------------------------- модель

class Machine:
    """Модель 16-разрядной ЭВМ на БИС К1804."""

    def __init__(self, cells, variant=100, rom=256):
        self.cells = dict(cells)
        self.variant = variant
        self.rom = rom
        self.reg = {f"R{i:o}": 0 for i in range(16)}   # R0..R17 восьмеричные имена
        self.reg.update({"RQ": 0, "PSW": 0, "MAR": 0, "RDI": 0, "RDO": 0,
                         "BI": 0, "ZI": 0, "RK": 0, "CT": 0, "RA": 0,
                         "CMK": 1})
        self.mem = {}
        self.stack = []
        self.addr = 0
        self.takt = 0
        self.halted = False
        self.trace = []
        self.trace_stops = []
        self.reg_trace = []

    # ----- регистровый файл по номеру 0..15
    def r(self, n):
        return self.reg[f"R{n:o}"]

    def setr(self, n, v):
        self.reg[f"R{n:o}"] = v & 0xFFFF

    # ----- мультиплексор адреса (M5/M6)
    def _mux(self, code):
        if 0o20 <= code <= 0o27:
            return self.reg["RK"] & 7
        if 0o30 <= code <= 0o37:
            return (self.reg["RK"] >> 6) & 7
        return code

    def _read_mem(self):
        v = self.mem.get(self.reg["MAR"] & 0xFFFF, 0)
        self.reg["RDO"] = v
        self.reg["BI"] = v
        self.reg["RDI"] = v
        return v

    def _write_mem(self):
        self.mem[self.reg["MAR"] & 0xFFFF] = self.reg["RDO"] & 0xFFFF

    def step(self):
        """Выполнить одну микрокоманду. Возвращает (addr, поля)."""
        addr = self.addr
        f = dict(zip(NAMES, self.cells.get(addr, (0,) * 15)))
        M1 = f["M1"]
        M2, M3, M4, M5, M6 = f["M2"], f["M3"], f["M4"], f["M5"], f["M6"]
        M7, M8, M9, M10 = f["M7"], f["M8"], f["M9"], f["M10"]
        M11, M12, M13, M14, M15 = (f["M11"], f["M12"], f["M13"],
                                   f["M14"], f["M15"])
        psw = self.reg["PSW"]

        A = self.r(self._mux(M5)) if self._mux(M5) < 16 else 0
        B = self.r(self._mux(M6)) if self._mux(M6) < 16 else 0

        # ---- шина D (M12)
        RDI, ZI, BI = self.reg["RDI"], self.reg["ZI"], self.reg["BI"]
        if M12 == 0:
            D = RDI
        elif M12 == 1:
            D = ZI
        elif M12 == 2:
            D = M1
        elif M12 == 3:
            D = psw
        elif M12 == 4:
            D = RDI; self.reg["RDI"] = BI
        elif M12 == 5:
            D = ZI; self.reg["RDI"] = BI
        elif M12 == 6:
            D = M1; self.reg["RDI"] = BI
        else:
            D = RDI; self.reg["RDI"] = BI; self.reg["RK"] = BI
        D &= 0xFFFF

        # ---- источники АЛУ (M9)
        Q = self.reg["RQ"]
        src = {0: (A, Q), 1: (A, B), 2: (0, Q), 3: (0, B),
               4: (0, A), 5: (D, A), 6: (D, Q), 7: (D, 0)}[M9]
        R, S = src

        # ---- вход переноса (M8)
        C0 = {0: 0, 1: 1, 2: psw & 1, 3: (~psw) & 1}[M8]

        # ---- АЛУ (M10)
        if M10 == 0:
            full = R + S + C0
            F = full & 0xFFFF
            C16 = 1 if full > 0xFFFF else 0
            OVR = 1 if (~(R ^ S) & (R ^ F) & 0x8000) else 0
        elif M10 == 1:
            full = S + (~R & 0xFFFF) + C0
            F = full & 0xFFFF
            C16 = 1 if full > 0xFFFF else 0
            OVR = 1 if ((S ^ R) & (S ^ F) & 0x8000) else 0
        elif M10 == 2:
            full = R + (~S & 0xFFFF) + C0
            F = full & 0xFFFF
            C16 = 1 if full > 0xFFFF else 0
            OVR = 1 if ((R ^ S) & (R ^ F) & 0x8000) else 0
        else:
            F = {3: R | S, 4: R & S, 5: (~R & 0xFFFF) & S,
                 6: R ^ S, 7: ~(R ^ S) & 0xFFFF}[M10]
            C16 = 0
            OVR = 0
        F &= 0xFFFF
        Z = 1 if F == 0 else 0
        F15 = (F >> 15) & 1

        # ---- сдвигатель и приёмник (M11 + M7)
        sh_in = {0: 0, 1: None, 2: psw & 1, 3: F15 ^ OVR}[M7]
        shift_out = 0
        Qnew = Q
        Bnew = B
        if M11 == 0:
            Qnew = F
        elif M11 == 1:
            pass
        elif M11 == 2:
            Bnew = F
        elif M11 == 3:
            Bnew = F
        elif M11 == 4:
            shift_out = F & 1
            Bnew = ((F >> 1) | ((0 if sh_in is None else sh_in) << 15)) & 0xFFFF
            Qnew = ((Q >> 1) | ((shift_out if sh_in is None else 0) << 15)) & 0xFFFF
        elif M11 == 5:
            shift_out = F & 1
            Bnew = ((F >> 1) | ((0 if sh_in is None else sh_in) << 15)) & 0xFFFF
        elif M11 == 6:
            shift_out = F15
            Bnew = ((F << 1) | (0 if sh_in is None else sh_in)) & 0xFFFF
            Qnew = ((Q << 1) | (shift_out if sh_in is None else 0)) & 0xFFFF
        else:  # M11 == 7
            shift_out = F15
            Bnew = ((F << 1) | (0 if sh_in is None else sh_in)) & 0xFFFF

        # ---- запись в регистровый файл (приёмник — адрес B)
        bnum = self._mux(M6)
        if M11 in (2, 3, 4, 5, 6, 7) and bnum < 16:
            self.setr(bnum, Bnew)
        if M11 in (0, 4, 6):
            self.reg["RQ"] = Qnew & 0xFFFF

        # ---- Y-шина (M11) и её приёмники (M14)
        Y = B if M11 == 2 else F
        if M14 == 1:
            self.reg["RDO"] = Y
        elif M14 == 2:
            self.reg["MAR"] = Y

        # ---- регистр состояния (M13)
        if M13 == 1:
            self.reg["PSW"] = (C16 | (OVR << 1) | (Z << 2) | (F15 << 3))
        elif M13 == 2:
            self.reg["PSW"] = ((shift_out & 1) | (OVR << 1) | (Z << 2) |
                               ((F15 ^ OVR) << 3))
        elif M13 == 3:
            self.reg["PSW"] = Y & 0xFF

        # ---- обмен с ОЗУ (M15)
        if M15 == 1:
            self._read_mem()
        elif M15 == 2:
            self._write_mem()

        # ---- условие для БМУ (M3, M2)
        psw = self.reg["PSW"]
        flag = {0: psw & 1, 1: (psw >> 1) & 1, 2: (psw >> 2) & 1,
                3: (psw >> 3) & 1, 4: (psw >> 4) & 1, 5: (psw >> 5) & 1,
                6: 0, 7: 0}[M3]
        cond = flag ^ (M2 & 1)

        # ---- БМУ (M4)
        nxt = (addr + 1) & 0xFFF
        if M4 == 0:                      # JZ
            nxt = 0
        elif M4 == 1:                    # CJS
            if cond:
                self.stack.append(nxt)
                nxt = M1 & 0xFFF
        elif M4 == 2:                    # JMAP
            nxt = self.reg["RK"] & 0xFF
        elif M4 == 3:                    # CJP
            if cond:
                nxt = M1 & 0xFFF
        elif M4 == 4:                    # PUSH
            if cond:
                self.stack.append(nxt)
            self.reg["CT"] = M1 & 0xFFF
        elif M4 == 5:                    # JSRP
            if cond:
                self.stack.append(nxt)
                nxt = M1 & 0xFFF
        elif M4 == 6:                    # CJV
            if cond:
                nxt = self.reg["RK"] & 0xFF
        elif M4 == 7:                    # JRP
            if cond:
                nxt = M1 & 0xFFF
        elif M4 == 8:                    # RFCT
            self.reg["CT"] = (self.reg["CT"] - 1) & 0xFFF
            if self.reg["CT"] != 0:
                nxt = self.stack[-1] if self.stack else 0
        elif M4 == 9:                    # RPCT
            if self.reg["CT"] != 0:
                nxt = M1 & 0xFFF
        elif M4 == 10:                   # CRTN
            if cond:
                nxt = self.stack.pop() if self.stack else 0
        elif M4 == 11:                   # CJPP
            if cond:
                nxt = self.stack.pop() if self.stack else 0
                nxt = M1 & 0xFFF
        elif M4 == 12:                   # CRTN (безусловный/условный возврат)
            if cond:
                nxt = self.stack.pop() if self.stack else 0
        elif M4 == 13:                   # CJPP
            if cond:
                if self.stack:
                    self.stack.pop()
                nxt = M1 & 0xFFF
        elif M4 == 14:                   # LDCT
            self.reg["CT"] = M1 & 0xFFF
        elif M4 == 15:                   # JP
            nxt = M1 & 0xFFF
        # M4 == 16 -> CONT (последовательная выборка), 17 -> JP

        self.takt += 1
        self.reg["CMK"] = (self.reg["CMK"] + 1) & 0xFFFF
        self.addr = nxt & (self.rom - 1)
        self.trace.append((addr, f))
        return addr, f

    # ----- прогон
    def run(self, start, end, ticks=300, breakpoints=(), watch=()):
        """Прогон до адреса end (включительно) или исчерпания тактов.
        Возвращает список «остановок»: (addr, поля, такт, снимок регистров)."""
        self.addr = start
        stops = []
        for _ in range(ticks):
            before = self.addr
            addr, f = self.step()
            snap = {k: self.reg[k] for k in watch}
            snap["PSW"] = self.reg["PSW"]
            stops.append((before, f, self.takt, self.addr, snap))
            self.trace_stops.append((before, f, self.takt, self.addr, snap))
            self.reg_trace.append({k: self.reg[k] for k in watch})
            if self.addr == end:
                break
        return stops


# ---------------------------------------------------------------- печать

def oct_cols(cells):
    """Строки таблицы M1..M15 в восьмеричном виде."""
    out = []
    for addr in sorted(cells):
        v = cells[addr]
        out.append((addr, ["%o" % x for x in v]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Модель GR1804 (.PZU)")
    ap.add_argument("--list", metavar="FILE", help="вывести листинг .PZU")
    ap.add_argument("--run", metavar="FILE", help="выполнить .PZU")
    ap.add_argument("--rom", type=int, default=256, help="объём ПЗУ (256/512)")
    ap.add_argument("--start", type=lambda s: int(s, 8), default=0)
    ap.add_argument("--end", type=lambda s: int(s, 8), default=0)
    ap.add_argument("--ticks", type=int, default=300)
    ap.add_argument("--bp", default="", help="точки останова через запятую (восьм.)")
    ap.add_argument("--regs", default="R0,R1,R2,RQ,PSW")
    ap.add_argument("--set", default="", help="начальные регистры: R1=5,R2=20,...")
    args = ap.parse_args(argv)

    path = args.list or args.run
    if not path:
        ap.print_help()
        return 1
    cells = decode_pzu(open(path, "rb").read())

    if args.list:
        print("Адрес  " + " ".join("%3s" % n for n in NAMES))
        for addr, cols in oct_cols(cells):
            print("%5o  " % addr + " ".join("%3s" % c for c in cols))
        return 0

    m = Machine(cells, rom=args.rom)
    for part in filter(None, args.set.split(",")):
        name, val = part.split("=")
        m.reg[name.strip()] = int(val.strip(), 8) & 0xFFFF
    watch = [r.strip() for r in args.regs.split(",") if r.strip()]
    bps = [int(x.strip(), 8) for x in args.bp.split(",") if x.strip()]
    stops = m.run(args.start, args.end, args.ticks, bps, watch)

    print("Адрес старта                    : %o" % args.start)
    print("Адрес окончания моделирования   : %o" % args.end)
    print("Количество тактов моделирования : %d" % args.ticks)
    def snap(s):
        return "  ".join("%s = %o" % (k, s[k]) for k in watch)
    print(snap(stops[0][4]) if stops else "")
    for before, f, takt, nxt, s in stops:
        if before not in bps and nxt != args.end:
            continue
        print()
        print("Addr     " + " ".join("%3s" % n for n in NAMES))
        print("%5o" % before + "".join("%4o" % x for x in tuple(f.values())))
        print("Адрес следующей микрокоманды :%o  TAKT=%6d" % (nxt, takt))
        print(snap(s))
    print("\nОкончание моделирования")
    return 0


if __name__ == "__main__":
    sys.exit(main())
