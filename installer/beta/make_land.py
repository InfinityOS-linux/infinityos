"""Generate land.json from Natural Earth, offline at runtime.

python3 make_land.py ne_110m_land.geojson ne_50m_admin_0_countries.geojson > land.json
https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_110m_land.geojson
https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_50m_admin_0_countries.geojson
"""
import json
import math
import sys


def sample(features):
    # Intersect latitude rings with the coastline. Reduce samples towards
    # the poles to keep the visual distance between neighboring dots even.
    edges = [(a, b) for f in features for ring in f['geometry']['coordinates']
             for a, b in zip(ring, ring[1:])]
    for lat in range(-88, 90, 2):
        cuts = sorted(x + (lat-y)*(u-x)/(v-y) for (x,y), (u,v) in edges
                      if (y > lat) != (v > lat))
        count = round(180 * math.cos(math.radians(lat)))
        row = [round(i * 360/count - 180, 2) for i in range(count)
               if sum(x < i * 360/count - 180 for x in cuts) % 2]
        if row:
            yield [lat, row]


def poland(features):
    # Local projection for a 38px country badge, with north up.
    shape = next(f for f in features if f['properties']['ADM0_A3'] == 'POL')
    ring = shape['geometry']['coordinates'][0]
    return [[round((lon-19.15)*6.2*math.cos(math.radians(52)), 1),
             round((52.12-lat)*6.2, 1)] for lon, lat in ring]


if __name__ == '__main__':
    with open(sys.argv[1]) as land, open(sys.argv[2]) as countries:
        data = {'land':list(sample(json.load(land)['features'])),
                'poland':poland(json.load(countries)['features'])}
        print(json.dumps(data, separators=(',', ':')))
