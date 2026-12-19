mod osm;
#[cfg(test)]
mod tests;

use anyhow::{Context, Result, bail, ensure};
use reqwest::Url;
use rusqlite::{Connection, TransactionBehavior, params};
use serde::{Deserialize, Serialize};
use std::{
    collections::HashSet,
    env,
    fs::File,
    io::{self, Read, Write},
    time::Duration,
};
use time::{Date, OffsetDateTime, format_description::well_known::Iso8601};

const INPUT_LIMIT: u64 = 12 * 1024 * 1024;
const MAX_ROWS: usize = 20_000;
const USAGE: &str = "Usage:
  aji-collector fetch DB CC CITY S W N E
  aji-collector overpass DB CC CITY S W N E FILE.json
  aji-collector pbf DB CC CITY S W N E FILE.osm.pbf
  aji-collector curated DB FILE.json
  aji-collector snapshot DB FILE.json
  aji-collector hold DB ID REASON
  aji-collector release DB ID
  aji-collector export DB [CC CITY]";

#[derive(Debug, Serialize, Deserialize, Default)]
#[serde(deny_unknown_fields)]
struct Venue {
    id: String,
    name: String,
    lat: f64,
    lon: f64,
    country: String,
    city: String,
    kind: String,
    cuisine: String,
    address: String,
    #[serde(
        default,
        deserialize_with = "optional_text",
        skip_serializing_if = "Option::is_none"
    )]
    district: Option<String>,
    #[serde(
        default,
        deserialize_with = "optional_text",
        skip_serializing_if = "Option::is_none"
    )]
    street: Option<String>,
    hours: String,
    phone: String,
    web: String,
    tags: Vec<String>,
    source: String,
    checked: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    edited: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    note: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    tabelog: String,
    #[serde(
        default,
        rename = "geoSource",
        skip_serializing_if = "String::is_empty"
    )]
    geo_source: String,
}

// Preserve the distinction between absent fields and explicit empty strings.
// JSON null and structured data are not valid address components.
fn optional_text<'de, D: serde::Deserializer<'de>>(
    d: D,
) -> std::result::Result<Option<String>, D::Error> {
    String::deserialize(d).map(Some)
}

fn address_part(value: Option<&str>, limit: usize) -> bool {
    value.is_none_or(|s| {
        clean(s, limit)
            && !s.contains([
                '<', '>', '\u{061c}', '\u{200e}', '\u{200f}', '\u{2028}', '\u{2029}', '\u{feff}',
            ])
    })
}

fn clean(s: &str, limit: usize) -> bool {
    s.len() <= limit
        && !s.chars().any(|c| {
            c.is_control() || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
}

fn valid_https(s: &str) -> bool {
    clean(s, 2048)
        && s.starts_with("https://")
        && !s.contains(['\\', ' '])
        && Url::parse(s).is_ok_and(|u| {
            u.scheme() == "https"
                && u.username().is_empty()
                && u.password().is_none()
                && u.port().is_none()
                && u.domain().is_some_and(|d| {
                    d.contains('.') && !d.ends_with(".local") && !d.ends_with(".localhost")
                })
        })
}

fn area_ok(cc: &str, city: &str) -> bool {
    cc.len() == 2
        && cc.bytes().all(|b| b.is_ascii_uppercase())
        && !city.trim().is_empty()
        && clean(city, 160)
}

impl Venue {
    fn validate(&self, curated: bool, today: Date) -> Result<()> {
        ensure!(
            !self.id.is_empty()
                && self.id.len() <= 100
                && self.id.bytes().all(|b| b.is_ascii_alphanumeric()
                    || b"-_.".contains(&b)
                    || (!curated && b == b'/')),
            "invalid identifier"
        );
        if !curated {
            let (kind, number) = self.id.split_once('/').context("invalid OSM identifier")?;
            ensure!(
                matches!(kind, "node" | "way" | "relation")
                    && number
                        .parse::<u64>()
                        .is_ok_and(|n| n > 0 && n.to_string() == number)
                    && self.source == format!("https://www.openstreetmap.org/{}", self.id),
                "OSM identifier and source mismatch"
            );
        }
        ensure!(
            !matches!(
                self.hours.trim().to_ascii_lowercase().as_str(),
                "off"
                    | "24/7 off"
                    | "closed"
                    | "24/7 closed"
                    | "temporarily closed"
                    | "permanently closed"
                    | "停業"
                    | "暫停營業"
                    | "歇業"
                    | "永久歇業"
                    | "閉店"
            ),
            "closure marker"
        );
        ensure!(area_ok(&self.country, &self.city), "invalid area");
        ensure!(
            address_part(self.district.as_deref(), 160),
            "invalid district"
        );
        ensure!(address_part(self.street.as_deref(), 320), "invalid street");
        ensure!(
            (-90.0..=90.0).contains(&self.lat) && (-180.0..=180.0).contains(&self.lon),
            "invalid coordinates"
        );
        ensure!(
            !self.name.trim().is_empty()
                && !self.kind.trim().is_empty()
                && [
                    &self.name,
                    &self.kind,
                    &self.cuisine,
                    &self.address,
                    &self.hours,
                    &self.phone,
                    &self.note
                ]
                .iter()
                .all(|s| clean(s, 1024)),
            "invalid text"
        );
        ensure!(
            self.tags.len() <= 50 && self.tags.iter().all(|s| clean(s, 128)),
            "invalid tags"
        );
        ensure!(
            valid_https(&self.source)
                && [&self.web, &self.geo_source, &self.tabelog]
                    .iter()
                    .all(|s| s.is_empty() || valid_https(s)),
            "invalid URL"
        );
        if !self.tabelog.is_empty() {
            ensure!(
                self.country == "JP"
                    && matches!(
                        Url::parse(&self.tabelog)?.domain(),
                        Some("tabelog.com" | "www.tabelog.com" | "s.tabelog.com")
                    ),
                "unexpected Tabelog host"
            );
        }
        if !self.edited.is_empty() {
            let edited = Date::parse(&self.edited, &Iso8601::DEFAULT)?;
            ensure!(
                edited.to_string() == self.edited
                    && self.edited <= self.checked
                    && edited.year() >= 2004,
                "invalid edit date"
            );
        }
        let day = Date::parse(&self.checked, &Iso8601::DEFAULT)?;
        ensure!(
            day.to_string() == self.checked && day <= today && day.year() >= 2004,
            "invalid snapshot date"
        );
        Ok(())
    }
}

fn read_limited(input: impl Read) -> Result<Vec<u8>> {
    let mut data = Vec::new();
    input.take(INPUT_LIMIT + 1).read_to_end(&mut data)?;
    ensure!(data.len() as u64 <= INPUT_LIMIT, "response exceeds 12 MiB");
    Ok(data)
}

fn connect(path: &str) -> Result<Connection> {
    let db = Connection::open(path)?;
    db.busy_timeout(Duration::from_secs(3))?;
    db.execute_batch(include_str!("schema.sql"))?;
    Ok(db)
}

// A complete OSM result replaces its own area. A curated file is additive.
// Reject duplicates and any failing row in a single transaction.
fn store(db: &mut Connection, region: &str, rows: &[Venue], today: Date) -> Result<()> {
    ensure!(
        !rows.is_empty() && rows.len() <= MAX_ROWS,
        "empty or oversized batch, no change"
    );
    let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
    let curated = region == "curated";
    let mut seen = HashSet::new();
    let replace_scope = !curated && region != "snapshot";
    if replace_scope {
        tx.execute(
            "UPDATE venue SET listed=0 WHERE region=? AND listed=1 AND checked<=?",
            params![region, rows[0].checked],
        )?;
    }
    {
        let mut persist = tx.prepare("INSERT INTO venue(id,region,country,city,checked,lat,lon,data,listed)
            VALUES (?1,?2,?3,?4,?5,?6,?7,?8,1)
            ON CONFLICT(id) DO UPDATE SET region=excluded.region, country=excluded.country, city=excluded.city,
            checked=excluded.checked, lat=excluded.lat, lon=excluded.lon, data=excluded.data, listed=1
            WHERE excluded.checked>=venue.checked")?;
        for (i, v) in rows.iter().enumerate() {
            v.validate(curated, today)
                .with_context(|| format!("row {}", i + 1))?;
            ensure!(seen.insert(&v.id), "duplicate identifier at row {}", i + 1);
            let changed = persist.execute(params![
                v.id,
                region,
                v.country,
                v.city,
                v.checked,
                v.lat,
                v.lon,
                serde_json::to_string(v)?
            ])?;
            ensure!(changed == 1, "older snapshot at row {}", i + 1);
        }
    }
    let mut withdrawn = 0;
    if replace_scope {
        withdrawn = tx.query_row(
            "SELECT count(*) FROM venue WHERE region=? AND listed=0",
            [region],
            |r| r.get::<_, i64>(0),
        )?;
    }
    tx.execute(
        "INSERT INTO batch(region, records, withdrawn) VALUES (?,?,?)",
        params![region, rows.len() as i64, withdrawn],
    )?;
    tx.commit()?;
    eprintln!(
        "{} records processed, {} unlisted in scope",
        rows.len(),
        withdrawn
    );
    Ok(())
}

// The DB is private. Only selected, validated fields can enter the public JSON.
fn export(
    db: &Connection,
    area: Option<(&str, &str)>,
    today: Date,
    mut writer: impl Write,
) -> Result<()> {
    let (cc, city) = area.unwrap_or_default();
    let cutoff = (today - time::Duration::days(30)).to_string();
    let sql = "SELECT data,region FROM venue WHERE listed=1 AND checked BETWEEN ?1 AND ?2
        AND NOT EXISTS (SELECT 1 FROM hold WHERE hold.id=venue.id)";
    let query = if area.is_some() {
        format!("{sql} AND country=?3 AND city=?4 ORDER BY id")
    } else {
        format!("{sql} ORDER BY id")
    };
    let mut stmt = db.prepare(&query)?;
    let now = today.to_string();
    let mut records = if area.is_some() {
        stmt.query(params![cutoff, now, cc, city])?
    } else {
        stmt.query(params![cutoff, now])?
    };
    writer.write_all(b"[")?;
    let mut count = 0;
    while let Some(record) = records.next()? {
        let v: Venue = serde_json::from_str(&record.get::<_, String>(0)?)?;
        v.validate(record.get::<_, String>(1)? == "curated", today)?;
        if count > 0 {
            writer.write_all(b",")?;
        }
        serde_json::to_writer(&mut writer, &v)?;
        count += 1;
    }
    writer.write_all(b"]\n")?;
    writer.flush()?;
    eprintln!("{count} records exported");
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [cmd, path, rest @ ..] = &args[..] else {
        bail!(USAGE)
    };
    let mut db = match cmd.as_str() {
        "export" | "hold" | "release" => {
            // A typo in the path must never create a blank database during publication.
            ensure!(
                std::path::Path::new(path).is_file(),
                "expected an existing local database"
            );
            let flags = if cmd == "export" {
                rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY
            } else {
                rusqlite::OpenFlags::SQLITE_OPEN_READ_WRITE
            };
            let db = Connection::open_with_flags(path, flags)?;
            db.busy_timeout(Duration::from_secs(3))?;
            db.execute_batch("PRAGMA trusted_schema=OFF;")?;
            db
        }
        "curated" | "snapshot" | "fetch" | "overpass" | "pbf" => {
            ensure!(
                !path.starts_with("file:") && path != ":memory:" && !path.trim().is_empty(),
                "expected a local database path"
            );
            connect(path)?
        }
        _ => bail!(USAGE),
    };
    let today = OffsetDateTime::now_utc().date();
    match (cmd.as_str(), rest) {
        ("curated" | "snapshot", [input]) => {
            let rows: Vec<Venue> = serde_json::from_slice(&read_limited(File::open(input)?)?)?;
            store(&mut db, cmd, &rows, today)
        }
        ("fetch" | "overpass" | "pbf", [cc, city, s, w, n, e, files @ ..]) => {
            let area = osm::Area::new(cc, city, [s.parse()?, w.parse()?, n.parse()?, e.parse()?])?;
            let rows = match (cmd.as_str(), files) {
                ("fetch", []) => area.fetch(&mut db)?,
                ("overpass", [file]) => area.decode(&read_limited(File::open(file)?)?)?,
                ("pbf", [file]) => area.pbf(file)?,
                _ => bail!(USAGE),
            };
            store(&mut db, &area.key(cmd == "pbf"), &rows, today)
        }
        ("hold", [id, reason]) => {
            ensure!(
                clean(reason, 512) && !reason.trim().is_empty(),
                "reason required"
            );
            db.execute(
                "INSERT OR REPLACE INTO hold(id,reason) VALUES (?,?)",
                params![id, reason],
            )?;
            Ok(())
        }
        ("release", [id]) => {
            ensure!(
                db.execute("DELETE FROM hold WHERE id=?", [id])? == 1,
                "no hold found"
            );
            Ok(())
        }
        ("export", []) => export(&db, None, today, io::BufWriter::new(io::stdout().lock())),
        ("export", [cc, city]) if area_ok(cc, city) => export(
            &db,
            Some((cc, city)),
            today,
            io::BufWriter::new(io::stdout().lock()),
        ),
        _ => bail!(USAGE),
    }
}
