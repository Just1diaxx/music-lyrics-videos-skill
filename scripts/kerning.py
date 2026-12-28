"""Kerning of a TrueType or OpenType font: how much closer or further apart two letters go. Pillow alone only reads an old table for it."""
import struct
from functools import lru_cache


class Kerning:
    def __init__(self, path):
        self.pairs, self.units, self.lookups, self.glyphs = {}, 1000, [], {}
        with open(path, "rb") as f:
            self.d = f.read()
        if self.d[:4] not in (b"\0\1\0\0", b"OTTO", b"true"):   # collections and web fonts are left without
            return
        tables = {self.d[p:p + 4]: self.u32(p + 8) for p in range(12, 12 + 16 * self.u16(4), 16)}
        if b"GPOS" not in tables or b"cmap" not in tables:
            return
        self.units = self.u16(tables[b"head"] + 18)
        self.read_cmap(tables[b"cmap"])
        self.read_gpos(tables[b"GPOS"])

    def u16(self, p):
        return struct.unpack_from(">H", self.d, p)[0]

    def i16(self, p):
        return struct.unpack_from(">h", self.d, p)[0]

    def u32(self, p):
        return struct.unpack_from(">I", self.d, p)[0]

    def read_cmap(self, base):
        for i in range(self.u16(base + 2)):
            t = base + self.u32(base + 8 + 8 * i)
            if self.u16(t) == 12:
                for g in range(self.u32(t + 12)):
                    a, b, first = struct.unpack_from(">III", self.d, t + 16 + 12 * g)
                    self.glyphs.update({c: first + c - a for c in range(a, b + 1)})
            elif self.u16(t) == 4:
                n = self.u16(t + 6)
                for s in range(0, n, 2):
                    end, start = self.u16(t + 14 + s), self.u16(t + 16 + n + s)
                    delta, at = self.u16(t + 16 + 2 * n + s), t + 16 + 3 * n + s
                    for c in range(start, min(end, 0xFFFE) + 1):
                        far = self.u16(at)
                        g = self.u16(at + far + 2 * (c - start)) if far else c
                        if g:
                            self.glyphs.setdefault(c, (g + delta) & 0xFFFF)

    def read_gpos(self, base):
        features, lookups = base + self.u16(base + 6), base + self.u16(base + 8)
        wanted = []
        for i in range(self.u16(features)):
            p = features + 2 + 6 * i
            if self.d[p:p + 4] == b"kern":
                f = features + self.u16(p + 4)
                wanted += [self.u16(f + 4 + 2 * k) for k in range(self.u16(f + 2))]
        for n in sorted(set(wanted)):
            lookup, subs = lookups + self.u16(lookups + 2 + 2 * n), []
            for k in range(self.u16(lookup + 4)):
                kind, sub = self.u16(lookup), lookup + self.u16(lookup + 6 + 2 * k)
                if kind == 9:
                    kind, sub = self.u16(sub + 2), sub + self.u32(sub + 4)
                if kind == 2:
                    subs.append((sub, self.coverage(sub + self.u16(sub + 2))))
            self.lookups.append(subs)

    def coverage(self, p):
        if self.u16(p) == 1:
            return {self.u16(p + 4 + 2 * i): i for i in range(self.u16(p + 2))}
        out = {}
        for i in range(self.u16(p + 2)):
            a, b, first = struct.unpack_from(">HHH", self.d, p + 4 + 6 * i)
            out.update({g: first + g - a for g in range(a, b + 1)})
        return out

    def group(self, p, g):
        if self.u16(p) == 1:
            i = g - self.u16(p + 2)
            return self.u16(p + 6 + 2 * i) if 0 <= i < self.u16(p + 4) else 0
        for i in range(self.u16(p + 2)):
            a, b, c = struct.unpack_from(">HHH", self.d, p + 4 + 6 * i)
            if a <= g <= b:
                return c
        return 0

    @lru_cache(None)
    def between(self, left, right):
        """In font sizes: negative brings the two letters closer."""
        a, b = self.glyphs.get(ord(left[-1])), self.glyphs.get(ord(right[0]))
        return sum(self.adjust(subs, a, b) for subs in self.lookups) / self.units if a and b else 0.0

    def adjust(self, subs, a, b):
        for sub, cover in subs:                               # the first subtable that has the pair decides
            if a not in cover:
                continue
            one, two = self.u16(sub + 4), self.u16(sub + 6)
            if not one & 4:
                continue
            skip, size = 2 * bin(one & 3).count("1"), 2 * (bin(one).count("1") + bin(two).count("1"))
            if self.u16(sub) == 1:
                pairs = sub + self.u16(sub + 10 + 2 * cover[a])
                for i in range(self.u16(pairs)):
                    p = pairs + 2 + (2 + size) * i
                    if self.u16(p) == b:
                        return self.i16(p + 2 + skip)
            else:
                ca, cb = self.group(sub + self.u16(sub + 8), a), self.group(sub + self.u16(sub + 10), b)
                return self.i16(sub + 16 + size * (ca * self.u16(sub + 14) + cb) + skip)
        return 0
