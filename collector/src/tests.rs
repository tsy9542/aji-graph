use super::*;
use serde_json::{Value, json};

fn day() -> Date {
    Date::from_calendar_date(2026, time::Month::December, 19).unwrap()
}
fn area() -> osm::Area<'static> {
    osm::Area::new("TW", "台北", [25.01, 121.51, 25.04, 121.53]).unwrap()
}
fn response(objects: Value) -> Vec<u8> {
    serde_json::to_vec(
        &json!({"osm3s":{"timestamp_osm_base":"2026-12-18T21:00:00Z"},"elements":objects}),
    )
    .unwrap()
}
fn node(id: u64, mut tags: Value) -> Value {
    if tags.get("opening_hours").is_none() {
        tags["opening_hours"] = json!("Mo-Fr 10:00-20:00");
    }
    json!({"type":"node","id":id,"lat":25.02,"lon":121.52,"tags":tags})
}
fn row(num: u64) -> Venue {
    let object = node(
        num,
        json!({"amenity":"cafe","name":"測試店","cuisine":"tea;bubble_tea"}),
    );
    area()
        .decode(&response(json!([object])))
        .unwrap()
        .pop()
        .unwrap()
}
fn list(db: &Connection, today: Date) -> Vec<Venue> {
    let mut bytes = Vec::new();
    export(db, None, today, &mut bytes).unwrap();
    serde_json::from_slice(&bytes).unwrap()
}

#[test]
fn rejects_invalid_coordinates_and_a_large_public_request() {
    for bounds in [
        [0., 179.9, 0.01, 180.1],
        [0., 0., f64::NAN, 0.1],
        [1., 1., 0., 0.],
    ] {
        assert!(osm::Area::new("TW", "台北", bounds).is_err());
    }
    let mut db = connect(":memory:").unwrap();
    let large = osm::Area::new("TW", "台北", [25., 121., 25.8, 121.8]).unwrap();
    assert!(large.fetch(&mut db).is_err()); // rejected before network access
    assert_eq!(
        db.query_row("SELECT count(*) FROM attempts", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        0
    );
}

#[test]
fn rate_limit_counts_attempts_in_a_rolling_day() {
    let mut db = connect(":memory:").unwrap();
    let t = 1_000_000;
    for i in 0..20 {
        osm::reserve(&mut db, t + i * 60).unwrap();
        assert!(osm::reserve(&mut db, t + i * 60 + 59).is_err());
    }
    assert!(osm::reserve(&mut db, t + 86_399).is_err());
    osm::reserve(&mut db, t + 86_400).unwrap();
}

#[test]
fn rejects_partial_oversized_and_broken_overpass_responses() {
    let mut doc: Value = serde_json::from_slice(&response(json!([]))).unwrap();
    doc["remark"] = json!("runtime error: timeout");
    assert!(area().decode(&serde_json::to_vec(&doc).unwrap()).is_err());
    assert!(area().decode(b"{").is_err());
    assert!(read_limited(io::repeat(0)).is_err());
}

#[test]
fn filters_lifecycle_markers_and_out_of_bounds_objects() {
    let mut outside = node(10, json!({"name":"測試店","amenity":"cafe"}));
    outside["lat"] = json!(25.5);
    let data = response(json!([
        node(1,json!({"name":"停業","amenity":"restaurant","disused:amenity":"restaurant"})),
        node(2,json!({"name":"歇業","shop":"tea","opening_hours":"closed"})),
        node(3,json!({"name":"撤離","amenity":"pub","end_date":"2024"})),
        node(4,json!({"name":"其他","shop":"shoes"})),
        node(5,json!({"name":"暫停","amenity":"cafe","business_status":"CLOSED_TEMPORARILY"})),
        node(6,json!({"name":"私人","amenity":"bar","access":"private"})),
        node(7,json!({"name":"季節","amenity":"pub","seasonal":"summer"})),
        node(8,json!({"name":"待確認","shop":"tea","opening_hours":""})),
        node(9,json!({"name":"新店","shop":"tea","start_date":"2027-03"})),
        node(11,json!({"name":"已歇業","shop":"tea"})),
        outside,
        {"type":"way","id":12,"center":{"lat":25.02,"lon":121.52},"tags":{"shop":"pastry","name":"點心","opening_hours":"24/7","website":"javascript:alert(1)"}}
    ]));
    let rows = area().decode(&data).unwrap();
    assert_eq!(rows.len(), 1);
    assert_eq!(rows[0].id, "way/12");
    assert_eq!(rows[0].checked, "2026-12-18");
    assert!(rows[0].web.is_empty());
    assert!(
        !serde_json::to_value(&rows[0])
            .unwrap()
            .as_object()
            .unwrap()
            .contains_key("status")
    );
}

#[test]
fn rejects_spoofed_source_identifier_and_invalid_dates() {
    let mut v = row(1);
    v.source.push('2');
    assert!(v.validate(false, day()).is_err());
    let mut v = row(2);
    v.edited = "2026-12-19".into();
    assert!(v.validate(false, day()).is_err());
    v.edited = "2026-02-29".into();
    assert!(v.validate(false, day()).is_err());
    v.edited = "2026-02-28".into();
    v.validate(false, day()).unwrap();
    v.checked = "2027-01-01".into();
    assert!(v.validate(false, day()).is_err());
}

#[test]
fn blocks_unsafe_links_and_forged_provider_domains() {
    for bad in [
        "javascript:alert(1)",
        "https://name@fake.org",
        "http://example.org",
        "https://127.0.0.1",
        "https://demo.local",
        "https://example.org:8080",
    ] {
        assert!(!valid_https(bad));
    }
    let mut v = row(1);
    v.id = "jp-test".into();
    v.country = "JP".into();
    v.tabelog = "https://tabelog.com.evil.example/tokyo".into();
    assert!(v.validate(true, day()).is_err());
    v.tabelog = "https://tabelog.com/tokyo/".into();
    v.validate(true, day()).unwrap();
}

#[test]
fn rolls_back_duplicate_or_out_of_order_batches() {
    let mut db = connect(":memory:").unwrap();
    store(&mut db, "snapshot", &[row(1)], day()).unwrap();
    assert!(store(&mut db, "snapshot", &[row(2), row(2)], day()).is_err());
    let mut old = row(1);
    old.checked = "2026-11-01".into();
    assert!(store(&mut db, "snapshot", &[row(3), old], day()).is_err());
    assert_eq!(list(&db, day()).len(), 1);
}

#[test]
fn a_completed_area_refresh_withdraws_missing_ids_but_not_a_partial_import() {
    let mut db = connect(":memory:").unwrap();
    let key = area().key(false);
    store(&mut db, &key, &[row(1), row(2)], day()).unwrap();
    assert!(store(&mut db, &key, &[], day()).is_err());
    assert_eq!(list(&db, day()).len(), 2);
    store(&mut db, &key, &[row(1)], day()).unwrap();
    assert_eq!(list(&db, day()).len(), 1);
    store(&mut db, "snapshot", &[row(3)], day()).unwrap();
    store(&mut db, "snapshot", &[row(4)], day()).unwrap();
    assert_eq!(list(&db, day()).len(), 3);
}

#[test]
fn a_hold_survives_reimport_and_stale_rows_are_excluded() {
    let mut db = connect(":memory:").unwrap();
    let mut old = row(1);
    old.checked = (day() - time::Duration::days(30)).to_string();
    store(&mut db, "snapshot", &[old, row(2)], day()).unwrap();
    assert_eq!(list(&db, day()).len(), 2);
    db.execute(
        "INSERT INTO hold(id,reason) VALUES ('node/2','conflict')",
        [],
    )
    .unwrap();
    store(&mut db, "snapshot", &[row(2)], day()).unwrap();
    assert_eq!(list(&db, day()).len(), 1);
    assert!(list(&db, day().next_day().unwrap()).is_empty());
}

#[test]
fn regional_exports_keep_well_formed_tags_and_bind_sql_values() {
    let mut db = connect(":memory:").unwrap();
    let mut special = row(1);
    special.city = "O'Fallon".into();
    store(&mut db, "snapshot", &[special, row(2)], day()).unwrap();
    let mut bytes = Vec::new();
    export(&db, Some(("TW", "O'Fallon")), day(), &mut bytes).unwrap();
    let out: Vec<Venue> = serde_json::from_slice(&bytes).unwrap();
    assert_eq!(out.len(), 1);
    assert_eq!(out[0].tags, vec!["tea", "bubble_tea"]);
    assert_eq!(out[0].id, "node/1");
}

#[test]
fn districts_and_streets_round_trip_across_chunks_and_old_data() {
    let mut db = connect(":memory:").unwrap();
    let legacy = row(10);
    let mut tw = row(20);
    tw.district = Some("大安區".into());
    tw.street = Some("信義路二段".into());
    let mut jp = row(30);
    jp.country = "JP".into();
    jp.city = "東京都".into();
    jp.district = Some("中央区".into());
    jp.street = Some("".into());
    store(&mut db, "snapshot", &[legacy, tw], day()).unwrap();
    store(&mut db, "snapshot", &[jp], day()).unwrap();

    let data = serde_json::to_value(list(&db, day())).unwrap();
    assert_eq!(data.as_array().unwrap().len(), 3);
    assert!(data[0].get("district").is_none());
    assert!(data[0].get("street").is_none());
    assert_eq!(data[1]["district"], "大安區");
    assert_eq!(data[1]["street"], "信義路二段");
    assert_eq!(data[2]["district"], "中央区");
    assert_eq!(data[2]["street"], "");

    let mut corrected = row(20);
    corrected.district = Some("大安區".into());
    corrected.street = Some("永康街".into());
    store(&mut db, "snapshot", &[corrected], day()).unwrap();
    let after = list(&db, day());
    assert_eq!(after.len(), 3);
    assert_eq!(after[1].street.as_deref(), Some("永康街"));
    let mut sanitized = row(40);
    sanitized.id = "jp-first".into();
    sanitized.country = "JP".into();
    sanitized.city = "京都".into();
    sanitized.district = Some("中京区".into());
    sanitized.street = Some("三条通".into());
    store(&mut db, "curated", &[sanitized], day()).unwrap();
    assert_eq!(list(&db, day())[0].street.as_deref(), Some("三条通"));
}

#[test]
fn rejects_bad_address_fields_without_committing_a_partial_chunk() {
    let mut db = connect(":memory:").unwrap();
    store(&mut db, "snapshot", &[row(1)], day()).unwrap();
    for field in ["district", "street"] {
        for invalid in [json!(null), json!(true), json!({}), json!([]), json!(123)] {
            let mut data = serde_json::to_value(row(2)).unwrap();
            data[field] = invalid;
            assert!(serde_json::from_value::<Venue>(data).is_err());
        }
        for invalid in [
            "<b>資料</b>",
            "a\0b",
            "x\nY",
            "a\u{202e}b",
            "a\u{2066}b",
            "Y\u{200f}",
            "a\u{2028}b",
        ] {
            let mut data = serde_json::to_value(row(2)).unwrap();
            data[field] = json!(invalid);
            let bad: Venue = serde_json::from_value(data).unwrap();
            assert!(store(&mut db, "snapshot", &[row(3), bad], day()).is_err());
        }
    }
    let mut bad = row(4);
    bad.district = Some("界".repeat(54));
    assert!(bad.validate(false, day()).is_err());
    bad.district = None;
    bad.street = Some("街".repeat(107));
    assert!(bad.validate(false, day()).is_err());
    assert_eq!(list(&db, day()).len(), 1);
}

#[test]
fn osm_uses_explicit_address_components_only() {
    let objects = response(json!([
        node(
            1,
            json!({"name":"咖啡","amenity":"cafe","addr:district":"中正區","addr:street":"青島東路"})
        ),
        node(
            2,
            json!({"name":"甜點","shop":"pastry","addr:city_district":"中央区","addr:block_number":"三丁目"})
        ),
        node(
            3,
            json!({"name":"茶屋","shop":"tea","addr:full":"只有地址，無分欄"})
        )
    ]));
    let rows = area().decode(&objects).unwrap();
    assert_eq!(rows[0].district.as_deref(), Some("中正區"));
    assert_eq!(rows[0].street.as_deref(), Some("青島東路"));
    assert_eq!(rows[1].district.as_deref(), Some("中央区"));
    assert!(rows[1].street.is_none());
    assert!(rows[2].district.is_none() && rows[2].street.is_none());
}

#[test]
fn lifecycle_view_distinguishes_source_membership_from_business_status() {
    let mut db = connect(":memory:").unwrap();
    let mut a = row(1);
    a.district = Some("大安區".into());
    let key = area().key(false);
    store(&mut db, &key, &[row(2), row(3)], day()).unwrap();
    store(&mut db, &key, &[a, row(3)], day()).unwrap();
    db.execute("INSERT INTO hold(id,reason) VALUES('node/3','review')", [])
        .unwrap();
    db.execute_batch(include_str!("schema.sql")).unwrap();
    let states: Vec<_> = db
        .prepare("SELECT snapshot_state,district FROM venue_audit ORDER BY id")
        .unwrap()
        .query_map([], |r| {
            Ok((r.get::<_, String>(0)?, r.get::<_, Option<String>>(1)?))
        })
        .unwrap()
        .collect::<Result<_, _>>()
        .unwrap();
    assert_eq!(
        states,
        vec![
            ("listed_unverified".into(), Some("大安區".into())),
            ("not_listed".into(), None),
            ("held".into(), None)
        ]
    );
}
