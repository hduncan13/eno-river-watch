import json, pathlib, datetime, urllib.request, urllib.parse
from shapely.geometry import shape
from pyproj import Geod

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / 'watershed-preview'
API = 'https://streamstats.usgs.gov/ss-delineate/v1/delineate/sshydro/NC'

def features(obj):
    if isinstance(obj, dict):
        if obj.get('type') == 'Feature' and obj.get('properties', {}).get('globalWshd') in (1, '1'):
            yield obj
        else:
            for v in obj.values():
                yield from features(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from features(v)

def main():
    OUT.mkdir(exist_ok=True)

    for site in json.loads((ROOT / 'watershed-outlets.json').read_text()):
        url = API + '?' + urllib.parse.urlencode({
            'lat': site['lat'],
            'lon': site['lon']
        })

        with urllib.request.urlopen(url, timeout=180) as r:
            raw = json.load(r)

        print("USGS response preview:", flush=True)
        print(json.dumps(raw, indent=2)[:12000], flush=True)

        (OUT / (site['id'] + '-raw.json')).write_text(
            json.dumps(raw, indent=2)
        )

        matches = list(features(raw))

        if len(matches) != 1:
            raise ValueError(
                f"{site['id']}: expected one global watershed, found {len(matches)}"
            )

        f = matches[0]
        g = shape(f['geometry'])

        if g.is_empty or not g.is_valid or g.geom_type not in ('Polygon', 'MultiPolygon'):
            raise ValueError('Invalid polygon')

        x, y, X, Y = g.bounds

        if not (-80 < x < X < -78 and 35 < y < Y < 37):
            raise ValueError('Unexpected geographic bounds')

        from shapely.geometry.polygon import orient

        polys = [g] if g.geom_type == 'Polygon' else list(g.geoms)

        area = sum(
            abs(Geod(ellps='WGS84').geometry_area_perimeter(
                orient(p, sign=1)
            )[0]) for p in polys
        ) / 2589988.110336

        delta = abs(area - site['expected_sqmi']) / site['expected_sqmi']

        if delta > 0.10:
            raise ValueError(
                f"{site['id']}: area {area:.2f} differs by over 10%"
            )

        f['properties'].update({
            'source': url,
            'retrieved_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'area_sqmi': area,
            'reference_sqmi': site['expected_sqmi'],
            'outlet': site,
            'review_status': 'candidate; not approved'
        })

        (OUT / (site['id'] + '.geojson')).write_text(
            json.dumps({
                'type': 'FeatureCollection',
                'features': [f]
            })
        )

        print(site['id'], round(area, 2), 'sq mi; candidate only')

if __name__ == '__main__':
    main()
