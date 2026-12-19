use super::{MAX_ROWS, Venue, area_ok, read_limited};
use anyhow::{Context, Result, bail, ensure};
use osmpbf::{BlobDecode, BlobReader, Element};
use reqwest::{blocking::Client, redirect::Policy};
use rusqlite::{Connection, TransactionBehavior};
use serde::Deserialize;
use std::{collections::HashMap, time::Duration};
use time::{OffsetDateTime, format_description::well_known::Rfc3339};

const PROVIDER: &str = "https://overpass-api.de/api/interpreter";
const AMENITIES: &str =
    "restaurant|cafe|fast_food|bar|pub|ice_cream|food_court|biergarten|juice_bar";
const SHOPS: &str =
    "bakery|pastry|confectionery|chocolate|tea|coffee|deli|beverages|ice_cream|cheese|wine|alcohol";
const CAP: usize = 3001;

type Tags = HashMap<String, String>;

#[derive(Debug, Deserialize)]
struct Center {
    lat: f64,
    lon: f64,
}
#[derive(Debug, Deserialize)]
struct Object {
    #[serde(rename = "type")]
    kind: String,
    id: u64,
    lat: Option<f64>,
    lon: Option<f64>,
    center: Option<Center>,
    #[serde(default)]
    tags: Tags,
}
#[derive(Deserialize)]
struct Timestamp {
    timestamp_osm_base: String,
}
#[derive(Deserialize)]
struct Snapshot {
    remark: Option<String>,
    osm3s: Timestamp,
    elements: Vec<Object>,
}

pub struct Area<'a> {
    cc: &'a str,
    city: &'a str,
    bounds: [f64; 4],
}

pub fn reserve(db: &mut Connection, now: i64) -> Result<()> {
    let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
    tx.execute("DELETE FROM attempts WHERE started<=?", [now - 86400])?;
    let (n, last): (i64, i64) = tx.query_row(
        "SELECT count(*), coalesce(max(started),0) FROM attempts",
        [],
        |r| Ok((r.get(0)?, r.get(1)?)),
    )?;
    ensure!(
        n < 20 && now - last >= 60,
        "public Overpass limit: 1/minute, 20 per day per database"
    );
    tx.execute("INSERT INTO attempts(started) VALUES (?)", [now])?;
    tx.commit()?;
    Ok(())
}

fn category<'a>(key: &str, value: &'a str) -> Option<&'a str> {
    let allow = match key {
        "amenity" => AMENITIES,
        "shop" => SHOPS,
        _ => return None,
    };
    allow.split('|').find(|k| *k == value)
}

// Treat lifecycle contradictions as reasons to suppress, never infer "open now".
fn suppressed(tags: &Tags) -> bool {
    const NEGATIVE: [&str; 16] = [
        "check_me",
        "fixme",
        "disused",
        "abandoned",
        "demolished",
        "removed",
        "destroyed",
        "razed",
        "closed",
        "vacant",
        "proposed",
        "planned",
        "construction",
        "ruins",
        "was",
        "former",
    ];
    if tags.get("access").is_some_and(|v| {
        matches!(
            v.trim().to_ascii_lowercase().as_str(),
            "no" | "private" | "members" | "employees" | "permit" | "restricted"
        )
    }) || tags.get("seasonal").is_some_and(|v| v != "no")
    {
        return true;
    }
    for (key, value) in tags {
        let v = value.trim().to_ascii_lowercase();
        if v.is_empty() || v == "no" || v == "false" {
            continue;
        }
        if matches!(
            key.split(':').next(),
            Some("name" | "description" | "opening_hours" | "note")
        ) && [
            "permanently closed",
            "temporarily closed",
            "closed down",
            "no longer exists",
            "fermé définitivement",
            "dauerhaft geschlossen",
            "cerrado permanentemente",
            "歇業",
            "歇业",
            "閉店",
            "停業",
            "停业",
            "休業",
            "永久關閉",
            "폐업",
            "휴업",
            "закрыто",
        ]
        .iter()
        .any(|marker| v.contains(marker))
        {
            return true;
        }
        if NEGATIVE.contains(&key.split(':').next().unwrap_or_default())
            || matches!(key.as_str(), "end_date" | "closed_date" | "demolished_date")
            || (key == "opening_hours"
                && matches!(v.as_str(), "off" | "closed" | "24/7 off" | "24/7 closed"))
            || (matches!(
                key.as_str(),
                "status" | "business_status" | "operational_status" | "amenity" | "shop"
            ) && (NEGATIVE.contains(&v.as_str()) || v.contains("closed")))
        {
            return true;
        }
    }
    false
}

impl<'a> Area<'a> {
    pub fn new(cc: &'a str, city: &'a str, bounds: [f64; 4]) -> Result<Self> {
        let [s, w, n, e] = bounds;
        ensure!(area_ok(cc, city), "invalid area");
        ensure!(
            s >= -90.0
                && w >= -180.0
                && n <= 90.0
                && e <= 180.0
                && n - s >= 0.00001
                && e - w >= 0.00001
                && n - s <= 1.0
                && e - w <= 1.0,
            "expected S W N E with 0.00001–1 degree sides"
        );
        Ok(Self { cc, city, bounds })
    }

    pub fn key(&self, pbf: bool) -> String {
        format!(
            "{}:{}:{}:{:?}",
            if pbf { "pbf" } else { "overpass" },
            self.cc,
            self.city,
            self.bounds
        )
    }

    fn contains(&self, lat: f64, lon: f64) -> bool {
        let [s, w, n, e] = self.bounds;
        (s..=n).contains(&lat) && (w..=e).contains(&lon)
    }

    fn query(&self) -> Result<String> {
        let [s, w, n, e] = self.bounds;
        ensure!(
            n - s <= 0.050001 && e - w <= 0.050001,
            "use PBF for areas wider than 0.05°"
        );
        let bbox = format!("{s:.7},{w:.7},{n:.7},{e:.7}");
        Ok(format!(
            r#"[out:json][timeout:20][maxsize:33554432];(nwr["amenity"~"^({AMENITIES})$"]["name"]({bbox});nwr["shop"~"^({SHOPS})$"]["name"]({bbox}););out center {CAP};"#
        ))
    }

    pub fn fetch(&self, db: &mut Connection) -> Result<Vec<Venue>> {
        let query = self.query()?;
        let client = Client::builder()
            .user_agent("AjiCollector/0.1 (+https://github.com/tsy9542)")
            .redirect(Policy::none())
            .retry(reqwest::retry::never())
            .https_only(true)
            .connect_timeout(Duration::from_secs(8))
            .timeout(Duration::from_secs(50))
            .build()?;
        reserve(db, OffsetDateTime::now_utc().unix_timestamp())?;
        let reply = client
            .get(PROVIDER)
            .query(&[("data", query)])
            .send()
            .map_err(reqwest::Error::without_url)?;
        ensure!(
            reply.status() == reqwest::StatusCode::OK,
            "Overpass {}. Check the service before retrying.",
            reply.status()
        );
        self.decode(&read_limited(reply)?)
    }

    pub fn decode(&self, bytes: &[u8]) -> Result<Vec<Venue>> {
        let snapshot: Snapshot = serde_json::from_slice(bytes)?;
        ensure!(
            snapshot.remark.is_none() && snapshot.elements.len() < CAP,
            "partial Overpass response, try a smaller area"
        );
        let checked = OffsetDateTime::parse(&snapshot.osm3s.timestamp_osm_base, &Rfc3339)?
            .to_offset(time::UtcOffset::UTC)
            .date()
            .to_string();
        let mut out = Vec::new();
        for mut obj in snapshot.elements {
            for value in obj.tags.values_mut() {
                *value = value.split_whitespace().collect::<Vec<_>>().join(" ");
            }
            ensure!(
                matches!(obj.kind.as_str(), "node" | "way" | "relation") && obj.id > 0,
                "bad object id"
            );
            let (lat, lon) = match (obj.lat, obj.lon, obj.center) {
                (Some(y), Some(x), _) => (y, x),
                (_, _, Some(c)) => (c.lat, c.lon),
                _ => bail!("no coordinates for {}/{}", obj.kind, obj.id),
            };
            if let Some(v) = self.convert(
                format!("{}/{}", obj.kind, obj.id),
                lat,
                lon,
                &obj.tags,
                &checked,
            ) {
                out.push(v);
            }
        }
        Ok(out)
    }

    fn convert(
        &self,
        id: String,
        lat: f64,
        lon: f64,
        fields: &Tags,
        checked: &str,
    ) -> Option<Venue> {
        if !self.contains(lat, lon) || suppressed(fields) {
            return None;
        }
        let pick = |keys: &[&str]| {
            keys.iter()
                .find_map(|k| fields.get(*k).map(|s| s.trim()).filter(|s| !s.is_empty()))
                .unwrap_or("")
        };
        let name = pick(&["name", "name:zh-Hant", "name:en"]);
        let hours = pick(&["opening_hours"]);
        let start = pick(&["start_date"]);
        let country = pick(&["addr:country"]);
        if name.is_empty()
            || (!country.is_empty() && !country.eq_ignore_ascii_case(self.cc))
            || (!start.is_empty()
                && start.chars().next().is_some_and(|c| c.is_ascii_digit())
                && start > checked)
            || !(hours.contains("24/7")
                || ((hours.contains('-') || hours.contains('~'))
                    && hours.matches(':').count() >= 2))
        {
            return None;
        }
        let kind = category("amenity", pick(&["amenity"]))
            .or_else(|| category("shop", pick(&["shop"])))?;
        let address = if let Some(full) = fields.get("addr:full") {
            full.clone()
        } else {
            [
                "addr:city",
                "addr:district",
                "addr:suburb",
                "addr:street",
                "addr:housenumber",
                "addr:unit",
            ]
            .iter()
            .filter_map(|k| fields.get(*k).map(|s| s.trim()))
            .collect::<Vec<_>>()
            .join(" ")
        };
        // Preserve only explicit address tags. A numbered Japanese block is not a street.
        let district = pick(&["addr:district", "addr:city_district"]);
        let street = pick(&["addr:street"]);
        let cuisine = pick(&["cuisine"]);
        let mut tags: Vec<_> = cuisine
            .split(';')
            .map(str::trim)
            .filter(|s| !s.is_empty() && s.len() <= 128)
            .take(20)
            .map(str::to_owned)
            .collect();
        for (key, label) in [
            ("takeaway", "外帶"),
            ("outdoor_seating", "戶外座位"),
            ("wheelchair", "輪椅可通行"),
        ] {
            if pick(&[key]) == "yes" {
                tags.push(label.to_owned());
            }
        }
        // Do not turn a free-form community link into a verified official website.
        let phone = pick(&["phone", "contact:phone"]);
        let phone = if phone.starts_with('+')
            && (8..=16).contains(&phone.bytes().filter(u8::is_ascii_digit).count())
            && phone.len() <= 30
            && phone[1..]
                .bytes()
                .all(|b| b.is_ascii_digit() || b" .()-".contains(&b))
        {
            phone
        } else {
            ""
        };
        Some(Venue {
            source: format!("https://www.openstreetmap.org/{id}"),
            id,
            name: name.into(),
            lat,
            lon,
            country: self.cc.into(),
            city: self.city.into(),
            kind: kind.into(),
            cuisine: cuisine.into(),
            address,
            district: (!district.is_empty()).then(|| district.to_owned()),
            street: (!street.is_empty()).then(|| street.to_owned()),
            hours: hours.into(),
            phone: phone.into(),
            tags,
            checked: checked.into(),
            ..Default::default()
        })
    }

    // Stream a trusted, sorted, non-history extract. Limit the retained points to the requested area.
    pub fn pbf(&self, path: &str) -> Result<Vec<Venue>> {
        let mut blobs = BlobReader::from_path(path)?;
        let header = blobs.next().context("empty PBF")??.to_headerblock()?;
        ensure!(
            !header
                .required_features()
                .iter()
                .any(|s| s == "HistoricalInformation"),
            "history PBF is unsupported"
        );
        let stamp = header
            .osmosis_replication_timestamp()
            .context("PBF replication timestamp required")?;
        let checked = OffsetDateTime::from_unix_timestamp(stamp)?
            .date()
            .to_string();
        let mut coords: HashMap<i64, (f64, f64)> = HashMap::new();
        let mut out = Vec::new();
        for blob in blobs {
            let blob = blob?;
            let BlobDecode::OsmData(block) = blob.decode()? else {
                bail!("unexpected PBF block")
            };
            for element in block.elements() {
                let (id, y, x, tags, edited) = match element {
                    Element::Node(n) if n.info().visible() && self.contains(n.lat(), n.lon()) => {
                        coords.insert(n.id(), (n.lat(), n.lon()));
                        if n.tags().next().is_none() {
                            continue;
                        }
                        (
                            format!("node/{}", n.id()),
                            n.lat(),
                            n.lon(),
                            owned(n.tags()),
                            n.info().milli_timestamp(),
                        )
                    }
                    Element::DenseNode(n)
                        if n.info().is_none_or(|info| info.visible())
                            && self.contains(n.lat(), n.lon()) =>
                    {
                        coords.insert(n.id(), (n.lat(), n.lon()));
                        if n.tags().next().is_none() {
                            continue;
                        }
                        (
                            format!("node/{}", n.id()),
                            n.lat(),
                            n.lon(),
                            owned(n.tags()),
                            n.info().map(|i| i.milli_timestamp()),
                        )
                    }
                    Element::Way(w)
                        if w.info().visible()
                            && w.tags().any(|(k, v)| category(k, v).is_some()) =>
                    {
                        let Some((y, x)) = way_center(w.refs(), &coords) else {
                            continue;
                        };
                        (
                            format!("way/{}", w.id()),
                            y,
                            x,
                            owned(w.tags()),
                            w.info().milli_timestamp(),
                        )
                    }
                    _ => continue,
                };
                if let Some(mut v) = self.convert(id, y, x, &tags, &checked) {
                    if let Some(ms) = edited.filter(|ms| *ms > 0) {
                        if stamp - (ms / 1000) > 730 * 86400 {
                            continue;
                        }
                        v.edited = OffsetDateTime::from_unix_timestamp(ms / 1000)?
                            .date()
                            .to_string();
                    }
                    out.push(v)
                }
                ensure!(
                    out.len() <= MAX_ROWS,
                    "more than {MAX_ROWS} venues, reduce area"
                );
            }
            ensure!(coords.len() <= 2_000_000, "too many nodes, reduce area");
        }
        Ok(out)
    }
}

fn owned<'t>(tags: impl Iterator<Item = (&'t str, &'t str)>) -> Tags {
    tags.map(|(k, v)| {
        (
            k.to_string(),
            v.split_whitespace().collect::<Vec<_>>().join(" "),
        )
    })
    .collect()
}

fn way_center(
    refs: impl Iterator<Item = i64>,
    coords: &HashMap<i64, (f64, f64)>,
) -> Option<(f64, f64)> {
    let (mut s, mut w, mut n, mut e) = (90f64, 180f64, -90f64, -180f64);
    for id in refs {
        let &(y, x) = coords.get(&id)?;
        s = s.min(y);
        w = w.min(x);
        n = n.max(y);
        e = e.max(x);
    }
    (n >= s).then_some(((s + n) * 0.5, (w + e) * 0.5))
}
