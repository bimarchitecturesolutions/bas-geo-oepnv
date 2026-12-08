#!/usr/bin/env python3
"""KOSTRA-DWD-2020 (Deutscher Wetterdienst) fuer BAS Geo aufbereiten.
Eingang: Ordner mit StatRR_KOSTRA-DWD-2020_D#####.csv.zip (22 Dauerstufen) und GIS_KOSTRA-DWD-2020_D00005.zip.
Ausgang: <out>/kostra/index.json (Rasterfelder mit Mittelpunkt) und <out>/kostra/z<Zeile>.json (Niederschlagshoehen hN in 1/10 mm).
Quelle: DWD Climate Data Center, KOSTRA-DWD-2020, doi:10.5676/DWD/KOSTRA-DWD-2020."""
import sys, os, io, re, csv, json, zipfile, glob

src, out = sys.argv[1], sys.argv[2]
D = [5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 360, 540, 720, 1080, 1440, 2880, 4320, 5760, 7200, 8640, 10080]
T = [1, 2, 3, 5, 10, 20, 30, 50, 100]

def num(s):
    s = s.strip().replace(',', '.')
    return float(s) if s else None

vals = {}  # rc -> [22][9]
for di, d in enumerate(D):
    zf = os.path.join(src, f'StatRR_KOSTRA-DWD-2020_D{d:05d}.csv.zip')
    with zipfile.ZipFile(zf) as z:
        name = [n for n in z.namelist() if n.lower().endswith('.csv')][0]
        txt = z.read(name).decode('utf-8-sig', 'replace')
    head = txt.split('\n', 1)[0]
    delim = ';' if head.count(';') >= head.count(',') else ','
    rd = csv.reader(io.StringIO(txt), delimiter=delim)
    cols = [c.strip() for c in next(rd)]
    if di == 0:
        print('CSV', name, 'Spalten:', cols)
    irc = next(i for i, c in enumerate(cols) if c.upper().startswith('INDEX_RC'))
    hn = {}
    for i, c in enumerate(cols):
        m = re.match(r'^HN_0*(\d+)A', c.upper())
        if m: hn[int(m.group(1))] = i
    miss = [t for t in T if t not in hn]
    if miss: sys.exit(f'{name}: HN-Spalten fehlen fuer T={miss}; Spalten: {cols}')
    n = 0
    for row in rd:
        if len(row) <= irc or not row[irc].strip(): continue
        rc = int(float(row[irc]))
        v = [num(row[hn[t]]) for t in T]
        if any(x is None or x < 0 for x in v): continue
        vals.setdefault(rc, [None] * len(D))[di] = [round(x * 10) for x in v]
        n += 1
    if di == 0 and n: print('Beispielzeile:', next(iter(vals.items())))
    print(f'D={d:5d} min: {n} Rasterfelder')
vals = {rc: v for rc, v in vals.items() if all(x is not None for x in v)}
print('vollstaendige Rasterfelder:', len(vals))

# Mittelpunkte der Rasterfelder aus dem GIS-Datensatz
import shapefile, pyproj
gz = glob.glob(os.path.join(src, 'GIS_KOSTRA-DWD-2020_D00005.zip'))[0]
tmp = os.path.join(src, 'gis'); os.makedirs(tmp, exist_ok=True)
with zipfile.ZipFile(gz) as z:
    print('GIS-Inhalt:', z.namelist()[:12]); z.extractall(tmp)
shp = glob.glob(os.path.join(tmp, '**', '*.shp'), recursive=True)[0]
prj = open(shp[:-4] + '.prj').read(); print('PRJ:', prj[:300])
tr = pyproj.Transformer.from_crs(pyproj.CRS.from_wkt(prj), 'EPSG:4326', always_xy=True)
r = shapefile.Reader(shp); fields = [f[0] for f in r.fields[1:]]; print('GIS-Felder:', fields, 'Anzahl:', len(r))
fi = next(i for i, f in enumerate(fields) if f.upper().startswith('INDEX_RC'))
cells = []
for sr in r.iterShapeRecords():
    rc = int(float(sr.record[fi]))
    if rc not in vals: continue
    b = sr.shape.bbox; lon, lat = tr.transform((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    cells.append([rc, round(lon * 1e4), round(lat * 1e4)])
print('Rasterfelder mit Lage:', len(cells), 'Zellgroesse (Karteneinheiten):', round(b[2] - b[0], 1), 'x', round(b[3] - b[1], 1))
if len(cells) < 0.95 * len(vals): sys.exit('zu wenige Rasterfelder mit Lage')

kd = os.path.join(out, 'kostra'); os.makedirs(kd, exist_ok=True)
json.dump({'quelle': 'Deutscher Wetterdienst, KOSTRA-DWD-2020, doi:10.5676/DWD/KOSTRA-DWD-2020', 'D': D, 'T': T, 'einheit': 'hN in 1/10 mm', 'cells': cells},
          open(os.path.join(kd, 'index.json'), 'w'), separators=(',', ':'))
rows = {}
for rc, v in vals.items(): rows.setdefault(rc // 1000, {})[rc] = v
for z, m in rows.items(): json.dump(m, open(os.path.join(kd, f'z{z}.json'), 'w'), separators=(',', ':'))
print('Zeilen-Dateien:', len(rows), 'Index-Groesse kB:', os.path.getsize(os.path.join(kd, 'index.json')) // 1024)
# Kontrolle gegen ein ACO-Protokoll (Ratingen, Spalte 101 / Zeile 131, T=5 a: 5 min 10,4 mm; 1440 min 50,4 mm; T=30 a: 5 min 493,3 l/(s ha))
t = vals.get(131101)
if t: print('Kontrolle 131101: hN(5min,5a)=', t[0][3] / 10, 'hN(1440min,5a)=', t[15][3] / 10, 'r(5min,30a)=', round(t[0][6] / 10 * 10000 / 300, 1), 'Lage:', [c for c in cells if c[0] == 131101])
else: print('Kontrolle: 131101 nicht gefunden; Beispiel-Schluessel:', sorted(vals)[:5], sorted(vals)[-5:])
