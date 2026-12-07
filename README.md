# BAS Geo – Fahrplandaten NRW

Wöchentliche Aufbereitung der Soll-Fahrplandaten (GTFS) zu Linien, Richtungen und Takt je Haltestelle in NRW für BAS Geo.

- Quelle: DELFI e.V. über gtfs.de (nv_free, rv_free, fv_free), Lizenz CC BY 4.0
- Ausgabe: GitHub Pages, `meta.json` und Kacheln `t/<iy>_<ix>.json` (0,05°)
- Je Haltestelle: `[linie, art, richtung, abfahrten 6–20 Uhr, takt HVZ (Median, min), mittlerer takt 6–20 Uhr (min), erste, letzte, alle Abfahrten (Minuten ab 0 Uhr)]`
- Stichtag: Dienstag in gut einer Woche
