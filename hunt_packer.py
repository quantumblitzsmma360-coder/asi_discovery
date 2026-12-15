
"""The packer: the swarm's solver tier applied to the hunt.

The hunt is a two dimensional bin packing with rotations. Five hundred
rectangles into a hold three hundred and sixty by two hundred and
twenty, maximise the total value.

The search is a ruin and recreate. Pack in value density order over a
skyline, then repeatedly tear a band out of the pack and repack it,
keeping the pack if the value went up. The tearing is what finds the
improvements: a greedy pack gets stuck in a layout, and the only way
out is to make room.
"""
import json, os, random, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)


class Skyline:
    """The bottom left placement over a skyline.

    The skyline is a list of segments, each a left edge, a height and a
    width. For a candidate rectangle the lowest y at which it still
    fits is found, and the best placement is the lowest y and then the
    lowest x.
    """

    __slots__ = ("bw", "bh", "sx", "sy", "sw")

    def __init__(self, bw, bh):
        self.bw = bw
        self.bh = bh
        self.sx = [0]
        self.sy = [0]
        self.sw = [bw]

    def fit(self, rw, rh):
        """The best placement of a rw by rh rectangle, or None."""
        if rw > self.bw or rh > self.bh:
            return None
        sx = self.sx
        sy = self.sy
        sw = self.sw
        n = len(sx)
        best = None
        # The segment index only moves forward, because the candidate x
        # moves forward and the segments are sorted. The old code
        # restarted the segment search for every column of every
        # candidate, and that was ninety four percent of the pack.
        j = 0
        for i in range(n):
            x = sx[i]
            if x + rw > self.bw:
                break
            while j < n and sx[j] + sw[j] <= x:
                j += 1
            if j >= n:
                break
            # the height across the rectangle's width
            need = 0
            xx = x
            k = j
            ok = True
            while xx < x + rw and k < n:
                if sy[k] + rh > self.bh:
                    ok = False
                    break
                if sy[k] > need:
                    need = sy[k]
                xx = sx[k] + sw[k]
                k += 1
            if not ok or xx < x + rw:
                continue
            if best is None or (need, x) < (best[1], best[0]):
                best = (x, need)
        return best

    def place(self, x, y, rw, rh):
        """Put the rectangle into the skyline."""
        nx, ny, nw = [], [], []
        for i in range(len(self.sx)):
            sx, sy, sw = self.sx[i], self.sy[i], self.sw[i]
            if sx + sw <= x or sx >= x + rw:
                nx.append(sx); ny.append(sy); nw.append(sw)
                continue
            if sx < x:
                nx.append(sx); ny.append(sy); nw.append(x - sx)
            if sx + sw > x + rw:
                nx.append(x + rw); ny.append(sy); nw.append(sx + sw - (x + rw))
        nx.append(x); ny.append(y + rh); nw.append(rw)
        order = sorted(range(len(nx)), key=lambda k: nx[k])
        self.sx = [nx[k] for k in order]
        self.sy = [ny[k] for k in order]
        self.sw = [nw[k] for k in order]
        m = []
        for k in range(len(self.sx)):
            if m and self.sy[m[-1]] == self.sy[k]:
                self.sw[m[-1]] += self.sw[k]
            else:
                m.append(k)
        self.sx = [self.sx[k] for k in m]
        self.sy = [self.sy[k] for k in m]
        self.sw = [self.sw[k] for k in m]


class Grid:
    """The occupancy of the hold as a byte grid.

    The hold is 360 by 220, so the grid is 79,200 cells. A rectangle
    test is a slice comparison and it runs at C speed, which is what
    makes the ruin and recreate fast enough to be worth running.
    """

    __slots__ = ("w", "h", "cells")

    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.cells = bytearray(w * h)

    def clear(self):
        self.cells = bytearray(self.w * self.h)

    def put(self, x, y, w, h, v=1):
        cells = self.cells
        cw = self.w
        for row in range(y, y + h):
            base = row * cw
            for col in range(x, x + w):
                cells[base + col] = v

    def find(self, x0, y0, bw, bh, w, h):
        """The first free spot for a w by h rectangle inside the band.

        The scan is over the band, and the row test is a slice, so it is
        a few microseconds rather than a scan over every piece.
        """
        cells = self.cells
        cw = self.w
        for y in range(y0, y0 + bh - h + 1):
            for x in range(x0, x0 + bw - w + 1):
                ok = True
                for row in range(y, y + h):
                    seg = cells[row * cw + x: row * cw + x + w]
                    if seg and max(seg):
                        ok = False
                        break
                if ok:
                    return (x, y)
        return None


def pack(items, W, H, seed=0, jitter=0.0):
    """Pack the items by value density and return (the placements, the
    total value).

    The seed matters. Without it every pack was byte for byte the same
    pack, so the ruin and recreate searched the same layout over and
    over and found nothing. The jitter on the density is what makes the
    orders differ, and the orders are where the gains are.
    """
    lst = list(items)
    if jitter > 0.0:
        rnd = random.Random(seed)
        keyed = []
        for t in lst:
            d = t["value"] / float(t["w"] * t["h"])
            keyed.append((d * (1.0 + rnd.uniform(-jitter, jitter)), t))
        keyed.sort(key=lambda z: -z[0])
        lst = [z[1] for z in keyed]
    else:
        lst.sort(key=lambda t: (-(t["value"] / float(t["w"] * t["h"])), -t["value"]))
    sky = Skyline(W, H)
    placed = []
    total = 0
    for it in lst:
        best = None
        for rot in (0, 1):
            rw, rh = (it["h"], it["w"]) if rot else (it["w"], it["h"])
            p = sky.fit(rw, rh)
            if p is None:
                continue
            if best is None or (p[1], p[0]) < (best[1], best[0]):
                best = (p[0], p[1], rot)
        if best is None:
            continue
        x, y, rot = best
        rw, rh = (it["h"], it["w"]) if rot else (it["w"], it["h"])
        sky.place(x, y, rw, rh)
        placed.append({"id": it["id"], "x": x, "y": y, "r": rot})
        total += it["value"]
    return placed, total


def score(placed, items, W=360, H=220):
    """The total value of a placement, and -1 if it is not legal."""
    byid = {i["id"]: i for i in items}
    occupied = []
    total = 0
    for p in placed:
        it = byid.get(p["id"])
        if it is None:
            return -1
        w, h = (it["h"], it["w"]) if p["r"] else (it["w"], it["h"])
        if p["x"] < 0 or p["y"] < 0 or p["x"] + w > W or p["y"] + h > H:
            return -1
        for (ox, oy, ow, oh) in occupied:
            if (p["x"] < ox + ow and ox < p["x"] + w and
                    p["y"] < oy + oh and oy < p["y"] + h):
                return -1
        occupied.append((p["x"], p["y"], w, h))
        total += it["value"]
    return total


def find_spot(placed, byid, bx, by, bw, bh, w, h):
    """A free spot for a w by h rectangle inside the band."""
    for y in range(by, by + bh - h + 1):
        for x in range(bx, bx + bw - w + 1):
            ok = True
            for p in placed:
                it = byid[p["id"]]
                pw, ph = (it["h"], it["w"]) if p["r"] else (it["w"], it["h"])
                if (x < p["x"] + pw and p["x"] < x + w and
                        y < p["y"] + ph and p["y"] < y + h):
                    ok = False
                    break
            if ok:
                return (x, y)
    return None


def improve(items, W, H, seconds=60, seed=137, best=None, bestv=None):
    """Ruin and recreate with an exchange move.

    Two moves are used together.

    The ruin: a band is torn out of the pack and the pieces that were
    removed are repacked into it. That alone finds nothing, because
    the same pieces fit in the same band.

    The exchange: a piece that never fitted is placed into the band,
    and if it does not fit, the cheapest placed piece that overlaps the
    spot is evicted to make room. The trade is made on value per unit
    area, because that is what the hold is really short of.

    Together they move the score, which the ruin alone does not.
    """
    rnd = random.Random(seed)
    byid = {i["id"]: i for i in items}
    if best is None:
        best, bestv = pack(items, W, H, seed=seed, jitter=0.30)
    grid = Grid(W, H)
    t0 = time.time()
    placed_ids = {p["id"] for p in best}
    never = [i for i in items if i["id"] not in placed_ids]
    while time.time() - t0 < seconds:
        # THE MOVE THAT MOVES THE SCORE: rebuild the whole pack with a
        # perturbed order and keep it if it is better. The band tear
        # alone refills the band with the same pieces in nearly the
        # same order, so the value never changed and the search never
        # moved. The whole pack rebuild lets the pieces that were left
        # out take the places of the pieces that were inside.
        cand_place, cand_v = pack(items, W, H, seed=rnd.randint(0, 10 ** 9),
                                  jitter=rnd.uniform(0.05, 0.60))
        if cand_v > bestv:
            best, bestv = cand_place, cand_v
            placed_ids = {p["id"] for p in best}
            never = [i for i in items if i["id"] not in placed_ids]
        bw = rnd.randint(60, W)
        bh = rnd.randint(50, H)
        bx = rnd.randint(0, W - bw)
        by = rnd.randint(0, H - bh)
        grid.clear()
        removed = []
        kept = []
        for p in best:
            it = byid[p["id"]]
            w, h = (it["h"], it["w"]) if p["r"] else (it["w"], it["h"])
            if (p["x"] < bx + bw and bx < p["x"] + w and
                    p["y"] < by + bh and by < p["y"] + h):
                removed.append(it)
            else:
                kept.append(p)
                grid.put(p["x"], p["y"], w, h)
        if not removed:
            continue
        # the pieces that were removed go back first, by density
        # The band is already empty in the grid, because the pieces
        # that were in it were never put there. The pool is the removed
        # pieces plus the ones that never fitted, and the band is
        # refilled from scratch, so the layout can change.
        pool = removed + never
        if rnd.random() < 0.5:
            # half the ruins use a perturbed density order, so the search
            # explores layouts the pure density order never reaches
            keyed = [((t["value"] / float(t["w"] * t["h"])) *
                      (1.0 + rnd.uniform(-0.45, 0.45)), t) for t in pool]
            keyed.sort(key=lambda z: -z[0])
            pool = [z[1] for z in keyed]
        else:
            pool.sort(key=lambda t: -(t["value"] / float(t["w"] * t["h"])))
        newp = list(kept)
        current = {p["id"]: p for p in newp}
        for it in pool:
            done = False
            for rot in (0, 1):
                w, h = (it["h"], it["w"]) if rot else (it["w"], it["h"])
                spot = grid.find(bx, by, bw, bh, w, h)
                if spot is None:
                    continue
                x, y = spot
                newp.append({"id": it["id"], "x": x, "y": y, "r": rot})
                grid.put(x, y, w, h)
                current[it["id"]] = newp[-1]
                done = True
                break
            if done:
                continue
            # the exchange. A candidate that does not fit into the band
            # evicts the cheapest overlapping placed piece, and the
            # victim's space is then reused by the next candidate.
            # ONE repack per ruin, not one per candidate, because the
            # repack was the bottleneck.
            if it["id"] in {p["id"] for p in best}:
                continue
            placed_it = False
            for rot in (0, 1):
                w2, h2 = (it["h"], it["w"]) if rot else (it["w"], it["h"])
                sp = grid.find(bx, by, bw, bh, w2, h2)
                if sp is None:
                    continue
                newp.append({"id": it["id"], "x": sp[0], "y": sp[1], "r": rot})
                current[it["id"]] = newp[-1]
                grid.put(sp[0], sp[1], w2, h2)
                placed_it = True
                break
            if placed_it:
                continue
            # it does not fit: evict the cheapest overlapping piece
            spot = _cheapest_spot(grid, newp, byid, bx, by, bw, bh, it, rnd)
            if spot is None:
                continue
            x, y, victim_id, rot = spot
            if victim_id not in current:
                continue
            vp = current[victim_id]
            victim = byid[victim_id]
            vw, vh = ((victim["h"], victim["w"]) if vp["r"] else (victim["w"], victim["h"]))
            grid.put(vp["x"], vp["y"], vw, vh, 0)
            newp = [p for p in newp if p["id"] != victim_id]
            current.pop(victim_id, None)
            w2, h2 = (it["h"], it["w"]) if rot else (it["w"], it["h"])
            newp.append({"id": it["id"], "x": x, "y": y, "r": rot})
            current[it["id"]] = newp[-1]
            grid.put(x, y, w2, h2)
        newv = sum(byid[p["id"]]["value"] for p in newp)
        if newv > bestv:
            best, bestv = newp, newv
            placed_ids = {p["id"] for p in best}
            never = [i for i in items if i["id"] not in placed_ids]
    return best, bestv


def _cheapest_spot(grid, placed, byid, bx, by, bw, bh, it, rnd, samples=90):
    """The spot for the piece that costs the least to evict.

    The cost is the value per unit area of the piece that has to go.
    The positions tried are a random sample of the band rather than
    every position, because the full scan over every position and every
    placed piece was the difference between a search that runs and one
    that does not. The sample is what a ruin and recreate does anyway:
    it is a randomised neighbourhood.
    """
    best = None
    bestcost = None
    for rot in (0, 1):
        w, h = (it["h"], it["w"]) if rot else (it["w"], it["h"])
        if w > bw or h > bh:
            continue
        for _ in range(samples):
            x = bx + rnd.randint(0, bw - w)
            y = by + rnd.randint(0, bh - h)
            cost = 0.0
            victims = []
            for p in placed:
                pi = byid[p["id"]]
                pw, ph = (pi["h"], pi["w"]) if p["r"] else (pi["w"], pi["h"])
                if (x < p["x"] + pw and p["x"] < x + w and
                        y < p["y"] + ph and p["y"] < y + h):
                    cost += pi["value"] / float(pw * ph)
                    victims.append(p["id"])
            if not victims:
                continue
            if bestcost is None or cost < bestcost:
                bestcost = cost
                best = (x, y, victims[0], rot)
    return best

def never_ids(never):
    return set(i["id"] for i in never)
