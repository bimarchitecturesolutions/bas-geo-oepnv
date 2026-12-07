#!/usr/bin/env python3
"""Fahrplan-Aufbereitung für BAS Geo: Linien, Richtungen und Takt je Haltestelle in NRW.

Eingang: GTFS-Pakete (z. B. gtfs.de nv_free/rv_free/fv_free, Daten von DELFI e.V., CC BY 4.0).
Ausgang: out/t/<iy>_<ix>.json (Kacheln 0,05° × 0,05°), out/meta.json.
Ausgewertet wird ein Werktag (Dienstag); Takt in der Hauptverkehrszeit (6–9 und 15–19 Uhr) als Median der Abstände.
"""
import csv, io, json, math, os, sys, zipfile, datetime, statistics
from array import array
from collections import defaultdict

BBOX = (50.30, 5.85, 52.56, 9.48)  # NRW mit Rand
TILE = 0.05

def ref_day(argv):
    if len(argv) > 2 and argv[2]: return datetime.date.fromisoformat(argv[2])
    d = datetime.date.today() + datetime.timedelta(days=7)
    return d + datetime.timedelta(days=(1 - d.weekday()) % 7)  # nächster Dienstag in einer Woche

def rows(z, name):
    try: f = z.open(name)
    except KeyError: return
    r = csv.reader(io.TextIOWrapper(f, encoding='utf-8-sig', newline=''))
    head = next(r, None)
    if not head: return
    idx = {h.strip(): i for i, h in enumerate(head)}
    for row in r:
        if row: yield idx, row

def g(idx, row, k, d=''):
    i = idx.get(k); return row[i] if i is not None and i < len(row) else d

def mins(t):
    try: h, m, *_ = t.split(':'); return int(h) * 60 + int(m)
    except Exception: return -1

def kind(rt, short):
    rt = int(rt or 3)
    if rt in (0, 900, 901, 902, 905, 906): return 'tram'
    if rt in (1, 401, 402, 400): return 'ubahn'
    if rt == 109: return 'sbahn'
    if rt in (101, 102, 103): return 'fern'
    if rt == 2 or 100 <= rt < 200:
        s = (short or '').upper()
        if s.startswith('S'): return 'sbahn'
        if s.startswith(('ICE', 'IC', 'EC', 'FLX', 'NJ')): return 'fern'
        return 'bahn'
    if rt in (4, 1000, 1200): return 'faehre'
    if rt in (6, 7, 1300, 1400, 5): return 'bahn'
    return 'bus'

def bearing(la1, lo1, la2, lo2):
    y = math.sin(math.radians(lo2 - lo1)) * math.cos(math.radians(la2)); x = math.cos(math.radians(la1)) * math.sin(math.radians(la2)) - math.sin(math.radians(la1)) * math.cos(math.radians(la2)) * math.cos(math.radians(lo2 - lo1))
    return (math.degrees(math.atan2(y, x)) + 360) % 360

def adiff(a, b): d = abs(a - b) % 360; return min(d, 360 - d)

def gap_median(m, lo, hi):
    s = sorted(x for x in m if lo <= x < hi)
    if len(s) < 2: return None
    gaps = [b - a for a, b in zip(s, s[1:]) if b > a]
    return statistics.median(gaps) if gaps else None

def process(zpath, day, P, tag):
    z = zipfile.ZipFile(zpath)
    dow = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'][day.weekday()]; ds = day.strftime('%Y%m%d')
    act = set()
    for idx, r in rows(z, 'calendar.txt'):
        if g(idx, r, dow) == '1' and g(idx, r, 'start_date') <= ds <= g(idx, r, 'end_date'): act.add(g(idx, r, 'service_id'))
    for idx, r in rows(z, 'calendar_dates.txt'):
        if g(idx, r, 'date') != ds: continue
        (act.add if g(idx, r, 'exception_type') == '1' else act.discard)(g(idx, r, 'service_id'))
    routes = {}
    for idx, r in rows(z, 'routes.txt'):
        sn = g(idx, r, 'route_short_name') or g(idx, r, 'route_long_name'); routes[g(idx, r, 'route_id')] = (sn.strip(), kind(g(idx, r, 'route_type'), sn))
    stops = {}
    for idx, r in rows(z, 'stops.txt'):
        try: la, lo = float(g(idx, r, 'stop_lat')), float(g(idx, r, 'stop_lon'))
        except ValueError: continue
        stops[g(idx, r, 'stop_id')] = (g(idx, r, 'stop_name').strip(), la, lo, g(idx, r, 'parent_station'))
    trips, tinfo = {}, []
    for idx, r in rows(z, 'trips.txt'):
        if g(idx, r, 'service_id') not in act: continue
        rid = g(idx, r, 'route_id')
        if rid not in routes: continue
        trips[g(idx, r, 'trip_id')] = len(tinfo); tinfo.append((rid, g(idx, r, 'trip_headsign').strip()))
    print(f'{tag}: {len(act)} Verkehrstage, {len(trips)} Fahrten am {day}', flush=True)
    nrw = {sid for sid, (n, la, lo, p) in stops.items() if BBOX[0] <= la <= BBOX[2] and BBOX[1] <= lo <= BBOX[3]}
    last_seq = array('i', [-1]) * len(tinfo); last_stop = [None] * len(tinfo)
    E_t, E_m, E_q, E_k, E_s, sidx = array('i'), array('i'), array('i'), array('i'), [], {}
    for idx, r in rows(z, 'stop_times.txt'):
        ti = trips.get(g(idx, r, 'trip_id'))
        if ti is None: continue
        try: q = int(g(idx, r, 'stop_sequence'))
        except ValueError: continue
        sid = g(idx, r, 'stop_id')
        if q > last_seq[ti]: last_seq[ti] = q; last_stop[ti] = sid
        if sid in nrw:
            m = mins(g(idx, r, 'departure_time') or g(idx, r, 'arrival_time'))
            if m < 0: continue
            k = sidx.get(sid)
            if k is None: k = sidx[sid] = len(E_s); E_s.append(sid)
            E_t.append(ti); E_m.append(m); E_q.append(q); E_k.append(k)
    print(f'{tag}: {len(E_t)} Halte in NRW', flush=True)
    stopkey = P['stopkey']; gkc = {}
    order = sorted(range(len(E_t)), key=lambda i: (E_t[i], E_q[i])); nxt = {}  # nächster Halt derselben Fahrt = Fahrtrichtung
    for a_, b_ in zip(order, order[1:]):
        if E_t[a_] == E_t[b_]: nxt[a_] = E_s[E_k[b_]]
    for i in range(len(E_t)):
        ti = E_t[i]
        if E_q[i] == last_seq[ti]: continue  # nur Ankunft am Endpunkt
        sid = E_s[E_k[i]]; n, la, lo, par = stops[sid]
        gk = gkc.get(sid)
        if gk is None: gk = gkc[sid] = stopkey(tag, sid, par, n, la, lo, stops)
        rid, hs = tinfo[ti]; ls = last_stop[ti]; end = stops.get(ls)
        if not hs and end: hs = end[0]
        nx = stops.get(nxt.get(i)) or end
        rk = tag + routes[rid][0] + '|' + routes[rid][1]  # gleiche Linie mit mehreren route_ids zusammenfassen
        P['agg'][(gk, rk)].append((E_m[i], hs, nx[1] if nx else la, nx[2] if nx else lo))
        if rk not in P['routes']: P['routes'][rk] = routes[rid]
    z.close()

def main():
    zips = [p for p in sys.argv[1].split(',') if p]; day = ref_day(sys.argv); out = sys.argv[3] if len(sys.argv) > 3 else 'out'
    groups, byname = {}, defaultdict(list)
    def stopkey(tag, sid, par, n, la, lo, stops):
        if par and par in stops: n, la, lo = stops[par][0], stops[par][1], stops[par][2]
        for key in byname[n]:  # gleicher Name innerhalb 250 m = eine Haltestelle (Bussteige, Gleise)
            gr = groups[key]
            if abs(gr['c'][0] - la) * 111000 < 250 and abs(gr['c'][1] - lo) * 70000 < 250:
                if len(gr['pts']) < 20: gr['pts'].append((la, lo))
                return key
        key = (n, len(byname[n])); byname[n].append(key); groups[key] = {'n': n, 'c': (la, lo), 'pts': [(la, lo)]}
        return key
    P = {'agg': defaultdict(list), 'routes': {}, 'stopkey': stopkey}
    for i, zp in enumerate(zips): process(zp, day, P, f'f{i}:')
    tiles = defaultdict(dict)
    by_stop = defaultdict(list)
    for (gk, rk), evs in P['agg'].items(): by_stop[gk].append((rk, evs))
    for gk, lst in by_stop.items():
        gr = groups[gk]; la = sum(p[0] for p in gr['pts']) / len(gr['pts']); lo = sum(p[1] for p in gr['pts']) / len(gr['pts'])
        lines = []
        for rk, evs in lst:
            short, kd = P['routes'][rk]
            hs_cnt = defaultdict(int); hs_b = {}
            hs_v = defaultdict(lambda: [0.0, 0.0])
            for m, hs, ela, elo in evs:
                hs_cnt[hs] += 1
                if (abs(ela - la) + abs(elo - lo)) > 1e-5: bb = math.radians(bearing(la, lo, ela, elo)); hs_v[hs][0] += math.sin(bb); hs_v[hs][1] += math.cos(bb)
            for hs in hs_cnt: v = hs_v.get(hs); hs_b[hs] = (math.degrees(math.atan2(v[0], v[1])) + 360) % 360 if v and (v[0] or v[1]) else None
            order = sorted(hs_cnt, key=lambda h: -hs_cnt[h]); dirs = []
            for h in order:
                b = hs_b[h]
                tgt = next((d for d in dirs if b is not None and d['b'] is not None and adiff(b, d['b']) < 90), None) if dirs else None
                if tgt is None and len(dirs) >= 2: tgt = min(dirs, key=lambda d: adiff(b, d['b']) if b is not None and d['b'] is not None else 999)
                if tgt is None: dirs.append({'b': b, 'hs': [h], 'm': []}); tgt = dirs[-1]
                else: tgt['hs'].append(h)
            hmap = {h: d for d in dirs for h in d['hs']}
            for m, hs, ela, elo in evs: hmap[hs]['m'].append(m % 1440)
            for d in dirs:
                ms = d['m']; day_n = sum(1 for x in ms if 360 <= x < 1200)
                hvz = [v for v in (gap_median(ms, 360, 540), gap_median(ms, 900, 1140)) if v]
                lines.append([short, kd, d['hs'][0] + (' u. a.' if len(d['hs']) > 1 else ''), day_n, round(min(hvz)) if hvz else None, round(840 / day_n, 1) if day_n else None, min(ms) if ms else None, max(ms) if ms else None, sorted(set(ms))])
        best = {}
        for l in lines:  # dieselbe Linie aus zwei Paketen (Nah-/Regionalverkehr) nur einmal
            k = (l[0], l[1], l[2])
            if k not in best or (l[3] or 0) > (best[k][3] or 0): best[k] = l
        lines = list(best.values())
        lines.sort(key=lambda l: (['sbahn', 'bahn', 'fern', 'ubahn', 'tram', 'bus', 'faehre'].index(l[1]) if l[1] in ['sbahn', 'bahn', 'fern', 'ubahn', 'tram', 'bus', 'faehre'] else 9, l[0], l[2]))
        tiles[(math.floor(la / TILE), math.floor(lo / TILE))][f'{la:.5f},{lo:.5f}'] = {'n': gr['n'], 'y': round(la, 6), 'x': round(lo, 6), 'l': lines}
    os.makedirs(out + '/t', exist_ok=True); n = 0
    for (iy, ix), st in tiles.items():
        with open(f'{out}/t/{iy}_{ix}.json', 'w', encoding='utf-8') as fh: json.dump(list(st.values()), fh, ensure_ascii=False, separators=(',', ':')); n += len(st)
    meta = {'stand': datetime.date.today().isoformat(), 'stichtag': day.isoformat(), 'kachel': TILE, 'haltestellen': n, 'felder': ['linie', 'art', 'richtung', 'abfahrten_6_20', 'takt_hvz_min', 'takt_mittel_6_20_min', 'erste_min', 'letzte_min', 'abfahrten_min'],
            'quelle': 'Fahrplandaten: DELFI e.V. (www.delfi.de) über gtfs.de, Lizenz CC BY 4.0; aufbereitet von BAS Tools (BAS Geo).'}
    with open(out + '/meta.json', 'w', encoding='utf-8') as fh: json.dump(meta, fh, ensure_ascii=False, indent=1)
    print(f'{n} Haltestellen in {len(tiles)} Kacheln', flush=True)

if __name__ == '__main__': main()
