// Leaflet 1.9.4 online-only overlay. The parent supplies map attribution.
// No prefetch, crawl, database, persistence or location tracking.
// A visible tile is fetched once per view and can use normal HTTP caching.
// onChange receives the currently visible, unfiltered selection; filter(fn)
// toggles markers locally. Never treat a POI as proof of opening hours.
//
// Browser smoke check: in a 450 x 380 px map at [25.03583856,121.51977539],
// z16 should produce visible named shops, with one entry per live ID.
// Click/hover a dot, filter to cafes and reset. At z14 the layer should
// clear and send no requests. A malformed tile or untrusted TileJSON host
// should emit 'error' without affecting the underlying map. Destroying an
// active layer should cancel further work. Data counts can change weekly.
const endpoint = 'https://tiles.openfreemap.org/planet';
const maxTiles = 12;
const maxMarkers = 350;
const maxConcurrent = 3;
const tileZoom = 14;
const world = 2 ** tileZoom;
const workerURL = new URL('./assets/vector-worker.mjs', import.meta.url);
const tilePattern = /^https:\/\/tiles\.openfreemap\.org\/planet\/[A-Za-z0-9_-]{1,80}\/\{z\}\/\{x\}\/\{y\}\.pbf$/;

// Stop on excessive *decompressed* response size, even with no Content-Length.
async function read(url, signal, limit) {
  const response = await fetch(url, { signal, credentials: 'omit', redirect: 'error' });
  if (!response.ok || !response.body) throw new Error('Tile unavailable');
  const reader = response.body.getReader();
  const chunks = [];
  let size = 0;
  for (;;) {
    const {done, value} = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > limit) {
      await reader.cancel();
      throw new Error('Tile too large');
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return bytes.buffer;
}

// Never use an arbitrary URL, query string, redirect or script from TileJSON.
async function getTemplate(signal) {
  const json = await read(endpoint, signal, 128 * 1024);
  const {tiles} = JSON.parse(new TextDecoder().decode(json));
  if (!Array.isArray(tiles) || typeof tiles[0] !== 'string' || !tilePattern.test(tiles[0])) {
    throw new Error('Unexpected tile source');
  }
  return tiles[0];
}

function currentView(map) {
  const {min, max} = map.getPixelBounds();
  const side = map.getZoomScale(map.getZoom(), tileZoom) * 256;
  const center = map.getCenter();
  const b = map.getBounds();
  const bounds = { west: b.getWest(), south: b.getSouth(), east: b.getEast(), north: b.getNorth() };
  const tiles = [];
  for (let i = Math.floor(min.x / side); i < Math.ceil(max.x / side); i++) {
    const x = (i % world + world) % world;
    const offset = (i - x) / world * 360;
    for (let y = Math.max(Math.floor(min.y / side),0); y < Math.min(Math.ceil(max.y / side), world); y++) {
      const d = (i + 0.5 - (min.x+max.x) / side / 2) ** 2 + (y + 0.5 - (min.y+max.y) / side / 2) ** 2;
      tiles.push({x, y, offset, bounds, d});
    }
  }
  tiles.sort((a,b) => a.d - b.d);
  return {center, tiles: tiles.slice(0, maxTiles), clipped: tiles.length > maxTiles};
}

function decode(bytes, tile, signal) {
  return new Promise((resolve, reject) => {
    const worker = new Worker(workerURL, {type: 'module'});
    function finish(result) {
      worker.terminate();
      signal.removeEventListener('abort', abort);
      clearTimeout(timer);
      if (Array.isArray(result)) resolve(result);
      else reject(new Error('Tile decoding failed'));
    }
    const abort = () => finish(null);
    const timer = setTimeout(abort, 4500);
    if (signal.aborted) return abort();
    signal.addEventListener('abort', abort, {once: true});
    worker.onerror = abort;
    worker.onmessageerror = abort;
    worker.onmessage = ({data}) => finish(data);
    worker.postMessage({...tile, bytes}, [bytes]);
  });
}

export function foodLayer(map, { onChange, onPick }) {
  const {L} = window;
  const markers = L.layerGroup().addTo(map);
  let template;
  let filter = () => true;
  let visible = [];
  let task;
  let timer;
  let destroyed = false;

  function draw() {
    markers.clearLayers();
    for (const {place, offset} of visible) {
      if (!filter(place)) continue;
      const title = document.createElement('span');
      title.textContent = place.name;
      const marker = L.circleMarker([place.lat, place.lon + offset], {
        radius: 6, color: '#fffaf1', weight: 1.5, fillColor: '#12675f',
        fillOpacity: 0.94, bubblingMouseEvents: false
      }).bindTooltip(title, {direction: 'top', offset: [0,-6]});
      marker.on('click', () => onPick(place));
      marker.addTo(markers);
    }
  }

  function stop() {
    clearTimeout(timer);
    task?.abort();
    task = undefined;
  }

  async function update() {
    stop();
    visible = [];
    draw();
    if (map.getZoom() < 15) return onChange([], 'zoom');
    const view = currentView(map);
    if (!view.tiles.length) return onChange([], 'zoom');
    const ctl = task = new AbortController();
    const watchdog = setTimeout(() => ctl.abort(), 16000);
    const found = new Map();
    let complete = 0;
    onChange([], 'loading');
    try {
      if (!template) template = await getTemplate(ctl.signal);
      async function renderTiles() {
        while (view.tiles.length && !ctl.signal.aborted) {
          const tile = view.tiles.shift();
          const url = template.replace('{z}', tileZoom).replace('{x}', tile.x).replace('{y}', tile.y);
          try {
            const bytes = await read(url, ctl.signal, 5 * 1024 * 1024);
            const points = await decode(bytes, tile, ctl.signal);
            for (const place of points) {
              const d = map.distance(view.center, [place.lat, place.lon + tile.offset]);
              found.set(place.id, {place, offset: tile.offset, d});
            }
            complete++;
          } catch { view.clipped = true; }
        }
      }
      await Promise.all(Array.from({length: maxConcurrent}, renderTiles));
    } catch { template = undefined; }
    finally { clearTimeout(watchdog); }
    if (destroyed || ctl !== task) return;
    if (!complete) {
      template = undefined;
      return onChange([], 'error');
    }
    visible = [...found.values()].sort((a,b) => a.d - b.d || a.place.id.localeCompare(b.place.id)).slice(0,maxMarkers);
    draw();
    onChange(visible.map(item => item.place), view.clipped || found.size > maxMarkers ? 'partial' : 'ready');
  }

  function schedule() {
    stop();
    timer = setTimeout(update, 230);
  }
  map.on('movestart', stop);
  map.on('moveend resize', schedule);
  schedule();
  return {
    filter(fn) {
      if (destroyed) return;
      filter = typeof fn === 'function' ? fn : () => true;
      draw();
    },
    destroy() {
      destroyed = true;
      stop();
      visible = [];
      map.off('movestart', stop);
      map.off('moveend resize', schedule);
      markers.remove();
    }
  };
}
