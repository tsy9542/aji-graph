// 離線地名索引。保留店家原始物件與地名寫法，只有比對鍵會轉換字形。
const levels = ['country', 'city', 'district', 'street']
const collator = new Intl.Collator('zh-Hant-TW', { numeric: true, sensitivity: 'base' })
const names = typeof Intl.DisplayNames === 'function'
  ? ['zh-Hant-TW', 'ja', 'en'].map(locale => new Intl.DisplayNames(locale, { type: 'region' }))
  : []
const variants = new Map(Object.entries({
  臺:'台', 區:'区', 縣:'県', 驛:'駅', 澀:'渋', 澤:'沢', 邊:'辺', 廣:'広',
  國:'国', 學:'学', 條:'条', 龍:'竜', 橫:'横', 樂:'楽', 會:'会', 灣:'湾'
}))
const text = value => typeof value === 'string' ? value.trim() : ''

function fold(value) {
  return text(value).normalize('NFKD').toLowerCase()
    .replace(/[\u0300-\u036f\s·・'’‐‑–-]/gu, '')
    .replace(/[臺區縣驛澀澤邊廣國學條龍橫樂會灣]/gu, letter => variants.get(letter))
    .replace(/[ぁ-ゖ]/gu, letter => String.fromCharCode(letter.charCodeAt(0) + 0x60))
    .normalize('NFC')
}

// 只解析精選店家已公開的完整地址。一般圖資缺欄時不猜地名。
function guideStreet(place) {
  const address = text(place.address).normalize('NFKC')
  if (place.country === 'TW') {
    return address.match(/(?:區|鄉|鎮|市)([^區鄉鎮市\d，,\s]{1,20}?(?:街|路|大道)(?:[一二三四五六七八九十\d]+段)?)/u)?.[1] || ''
  }
  if (place.country === 'JP') {
    return address.match(/[区區]([^区區\d\s,、]{1,20}?)(?=\d)/u)?.[1] || ''
  }
  if (place.country === 'KR') return address.match(/(\S+(?:길|로))\s+\d/u)?.[1] || ''
  const first = address.split(',')[0]
  if (place.country === 'AR') return first.match(/^(.+?)\s+\d+$/u)?.[1] || ''
  return first.match(/^\d+[a-z]?(?:[–-]\d+)?\s+(.+)$/iu)?.[1] || ''
}

// 每層以小整數代表地名。同一條路上的店共用一個比對鍵，不替每間店複製完整路徑。
function column() {
  const keys = ['']
  const codes = new Map([['', 0]])
  function add(value) {
    const key = fold(value)
    if (!codes.has(key)) {
      codes.set(key, keys.length)
      keys.push(key)
    }
    return codes.get(key)
  }
  return { keys, codes, add }
}

export function buildLocalities(rawPlaces) {
  const places = []
  const seen = new Set()
  const fallback = new Map()
  const fields = levels.map(column)
  const cache = new Map()
  const codes = new Uint32Array(rawPlaces.length * levels.length)
  function label(index, depth) {
    const value = text(places[index][levels[depth]])
    if (!depth) return value.toUpperCase()
    return depth === 3 && !value ? fallback.get(index) || '' : value
  }

  for (const place of rawPlaces) {
    if (!place || typeof place !== 'object') continue
    const id = place.id == null || place.id === '' ? place : place.id
    if (seen.has(id)) continue
    seen.add(id)
    const index = places.length
    places.push(place)
    if (place.note && !text(place.street)) fallback.set(index, guideStreet(place))
    for (let depth = 0; depth < 4; depth++) {
      const value = label(index, depth)
      const entry = depth + value
      let code = cache.get(entry)
      if (code === undefined) {
        code = fields[depth].add(value)
        // 高頻地名只正規化一次，同時避免大量罕見街道撐大快取。
        if (cache.size < 4096) cache.set(entry, code)
      }
      codes[4 * index + depth] = code
    }
  }
  seen.clear()
  cache.clear()

  // 0 是萬用值，-1 是指定了不存在的地名。不可讓查無資料退回全部店家。
  function constraints(selection, until = 4) {
    return levels.map((level, depth) => {
      const value = text(selection?.[level])
      if (depth >= until || !value) return 0
      return fields[depth].codes.get(fold(value)) || -1
    })
  }
  function matches(offset, wanted) {
    for (let depth = 0; depth < 4; depth++) {
      if (wanted[depth] && codes[offset + depth] !== wanted[depth]) return false
    }
    return true
  }
  function resolve(selection = {}) {
    const wanted = constraints(selection)
    if (wanted.includes(-1)) return []
    if (!wanted.some(Boolean)) return places.slice()
    const result = []
    for (let i = 0; i < places.length; i++) {
      if (matches(i * 4, wanted)) result.push(places[i])
    }
    return result
  }
  function options(level, selection = {}) {
    const depth = levels.indexOf(level)
    if (depth < 0) throw new RangeError('未知地名層級')
    const wanted = constraints(selection, depth)
    if (wanted.includes(-1)) return []
    const groups = new Map()
    for (let i = 0; i < places.length; i++) {
      const key = codes[i * 4 + depth]
      if (!key || !matches(i * 4, wanted)) continue
      const row = groups.get(key)
      if (row) row.count++
      else groups.set(key, {value: label(i, depth), count: 1})
    }
    return [...groups.values()].sort((a, b) => collator.compare(a.value, b.value))
  }

  const countries = fields[0].keys.map(code => {
    if (!/^[a-z]{2}$/.test(code)) return [code]
    return [code, ...names.map(n => fold(n.of(code.toUpperCase())))]
  })

  // 連寫的地址只在已知的行政區邊界拆詞，避免把「市民大道」等路名切開。
  function splitAddress(term) {
    if (!/[市県区都鄉鎮]/u.test(term) || fields.some(f => f.codes.has(term))) return [term]
    const parts = []
    for (let depth = 1; depth <= 2; depth++) {
      let longest = ''
      for (const key of fields[depth].keys) {
        if (key.length < 2 || key.length <= longest.length || !term.startsWith(key)) continue
        if (/[市県区都鄉鎮]$/u.test(key) || /[市県区都鄉鎮]/u.test(term[key.length] || '')) longest = key
      }
      if (!longest) continue
      parts.push(longest)
      term = term.slice(longest.length)
      if (!/[市県区都鄉鎮]$/u.test(longest)) term = term.replace(/^[市県区都鄉鎮]/u, '')
    }
    if (term) parts.push(term)
    return parts
  }

  function suggest(query, selection = {}, limit = 8) {
    const wanted = constraints(selection)
    if (!Number.isFinite(limit) || limit < 1 || wanted.includes(-1)) return []
    const tokens = text(query).split(/[\s,，、/›>]+/u).map(fold).filter(Boolean)
    if (!tokens.length || tokens.length > 30) return []
    const parts = [...new Set(tokens.flatMap(splitAddress))]
    if (parts.length > 30) return []

    // 先查每個相異地名，再用位元遮罩核對同一條路徑是否涵蓋所有關鍵字。
    const all = (1 << parts.length) - 1
    const hits = fields.map(({keys}, depth) => {
      const masks = new Uint32Array(keys.length)
      const scores = new Uint8Array(keys.length)
      for (let i = 1; i < keys.length; i++) {
        for (let t = 0; t < parts.length; t++) {
          const part = parts[t]
          const key = depth ? keys[i] : countries[i].find(name => name.includes(part))
          if (!key || !key.includes(part)) continue
          masks[i] |= 1 << t
          scores[i] = Math.max(scores[i], key === part ? 3 : key.startsWith(part) ? 2 : 1)
        }
      }
      return { masks, scores }
    })
    const groups = new Map()
    const minDepth = wanted.map(Boolean).lastIndexOf(true)
    for (let i = 0; i < places.length; i++) {
      const offset = i * 4
      if (!matches(offset, wanted)) continue
      let covered = 0
      for (let depth = 0; depth < 4; depth++) {
        const key = codes[offset + depth]
        const bits = hits[depth].masks[key]
        covered |= bits
        if (depth < minDepth || covered !== all || (!bits && depth !== minDepth)) continue
        let id = String(codes[offset])
        for (let j = 1; j <= depth; j++) id += '/' + codes[offset + j]
        const group = groups.get(id)
        if (group) group.count++
        else groups.set(id, { i, depth, count: 1, score: hits[depth].scores[key] })
      }
    }
    const compare = (a, b) => b.score - a.score || a.depth - b.depth || b.count - a.count ||
      collator.compare(label(a.i, a.depth), label(b.i, b.depth))
    return [...groups.values()].sort(compare).slice(0, limit).map(({i, depth, count}) => {
      const result = {
        country: label(i, 0),
        city: depth >= 1 ? label(i, 1) : '',
        district: depth >= 2 ? label(i, 2) : '',
        street: depth >= 3 ? label(i, 3) : '',
        count
      }
      // 缺行政區的街道相當於跨區查詢，數量也要與點選後一致。
      if (levels.some((level, d) => d < depth && !result[level])) {
        const filter = constraints(result)
        result.count = 0
        for (let j = 0; j < places.length; j++) if (matches(j * 4, filter)) result.count++
      }
      return result
    })
  }
  return { options, resolve, suggest }
}
