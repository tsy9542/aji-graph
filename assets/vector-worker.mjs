// Decode only the currently viewed section of an OpenFreeMap POI layer.
// No HTTP, persistent caching or storage in this module.
import { Pbf, VectorTile } from './vector.mjs';

const food = new Set([
  'restaurant', 'cafe', 'fast_food', 'bar', 'pub', 'ice_cream', 'bakery',
  'food_court', 'deli', 'confectionery', 'chocolate', 'tea', 'beverages',
  'coffee', 'pastry', 'wine', 'biergarten', 'bubble_tea', 'juice_bar',
]);
const osmTypes = [null, 'node', 'way', 'relation'];

function decode({bytes, x, y, bounds, offset}) {
  const {layers} = new VectorTile(new Pbf(new Uint8Array(bytes)));
  if (bytes.byteLength && !Object.keys(layers).length) throw new Error('Invalid tile');
  const poi = layers.poi;
  const output = [];
  if (!poi) return output;
  if (poi.length > 50000) throw new Error('POI limit');
  for (let index = 0; index < poi.length; index++) {
    const f = poi.feature(index);
    const p = f.properties;
    const kind = p.subclass || p.class;
    if (f.type !== 1 || !food.has(kind)) continue;
    const label = p.name || p['name:zh-Hant'] || p['name:en'];
    if (typeof label !== 'string') continue;
    const name = label.slice(0, 160).replace(/[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/g, '').trim();
    if (!name || !Number.isSafeInteger(f.id) || f.id < 1) continue;
    const {type, coordinates} = f.toGeoJSON(x,y,14).geometry;
    if (type !== 'Point') continue;
    const [lon,lat] = coordinates;
    if (!(lat >= bounds.south && lat <= bounds.north &&
      lon >= -180 && lon <= 180 && lon + offset >= bounds.west && lon + offset <= bounds.east)) continue;

    // Planetiler encodes the source type in the last decimal digit.
    // When no type can be identified, link to the map location only.
    const t = osmTypes[f.id % 10];
    const osm = t && f.id >= 10 ? t + '/' + Math.floor(f.id / 10) :
      '?mlat=' + lat.toFixed(6) + '&mlon=' + lon.toFixed(6) + '#map=18/' + lat.toFixed(6) + '/' + lon.toFixed(6);
    output.push({
      id: 'live-' + f.id, name, lat, lon, kind, source: 'https://www.openstreetmap.org/' + osm
    });
  }
  return output;
}

self.onmessage = ({data}) => {
  try { self.postMessage(decode(data)); }
  catch { self.postMessage(null); }
};
