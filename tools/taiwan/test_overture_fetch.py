"""以合成 STAC 與真實 Parquet 測試離線資料及安全失敗行為，不需網路。"""

import datetime as dt
import json
import random
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import MagicMock, patch

import overture_fetch as ov
import pyarrow as pa
import pyarrow.parquet as pq


def sample():
    # 三個各約 3 MiB 的列群，只有中間一組與臺灣相交。
    fields = {k: ["a", "b", "c"] for k in sorted(ov.REQUIRED)}
    fields["geometry"] = [random.Random(i).randbytes(3 * ov.MIB) for i in range(3)]
    for field in ov.BBOX:
        fields[field] = [100.0, 121.0, 139.0] if ".x" in field else [20.0, 25.0, 31.0]
    buf = pa.BufferOutputStream()
    pq.write_table(
        pa.table(fields),
        buf,
        compression="zstd",
        row_group_size=1,
        use_dictionary=False,
    )
    return buf.getvalue().to_pybytes()


class OvertureFetchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary = sample()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "snapshot"
        self.version = dt.datetime.now(dt.UTC).date().isoformat() + ".0"
        self.collection_url = ov._collection_url(self.version)
        self.link = self.collection_url.replace("collection.json", "00001/00001.json")
        self.aws = (
            ov.S3
            + self.version
            + "/theme=places/type=place/part-00001-5869a337-1c30-5f8b-b560-94c22616ff97-c000.zstd.parquet"
        )
        self.root = {
            "latest": self.version,
            "type": "Catalog",
            "id": "Overture Releases",
            "links": [
                {"rel": "self", "href": ov.URL},
                {
                    "rel": "child",
                    "latest": True,
                    "href": ov.STAC + self.version + "/catalog.json",
                },
            ],
        }
        self.collection = {
            "type": "Collection",
            "id": "place",
            "partition:file_count": 2,
            "extent": {
                "spatial": {
                    "bbox": [[-180, -89, 180, 89], [-110, -5, 0, 5], [99, 18, 140, 34]]
                }
            },
            "links": [
                {"rel": "self", "href": self.collection_url},
                {"rel": "item", "href": self.link.replace("00001", "00000")},
                {"rel": "item", "href": self.link},
            ],
        }
        self.item = {
            "id": "00001",
            "type": "Feature",
            "collection": "place",
            "bbox": [99, 18, 140, 34],
            "links": [
                {"rel": "self", "href": self.link},
                {"rel": "collection", "href": self.collection_url},
            ],
            "properties": {
                "datetime": ov._date(self.version),
                "num_rows": 3,
                "num_row_groups": 3,
            },
            "assets": {
                "aws": {
                    "href": self.aws,
                    "file:size": len(self.binary),
                    "type": "application/vnd.apache.parquet",
                }
            },
        }

    def get(self, url, span=None, size=None, tag=None):
        if span is None:
            return {
                ov.URL: self.root,
                self.collection_url: self.collection,
                self.link: self.item,
            }[url]
        self.assertEqual(url, self.aws)
        self.assertEqual(size, len(self.binary))
        return self.binary[span[0] : span[1]], '"' + "a" * 32 + '"'

    def fetch(self):
        with patch.object(ov, "_get", side_effect=self.get):
            return ov.fetch(self.out)

    def test_round_trip(self):
        files, report = self.fetch()
        path, indices = files[0]
        self.assertEqual(indices, [1])
        self.assertEqual(
            pq.ParquetFile(path).read_row_group(1, columns=["id"])["id"].to_pylist(),
            ["b"],
        )
        with patch.object(
            ov, "_get", side_effect=AssertionError("離線模式不得發出請求")
        ):
            self.assertEqual(ov.open_snapshot(self.out), (files, report))
        self.assertEqual(set(report), {"key", "url", "timestamp", "sha256"})
        self.assertEqual(report["key"], "Overture")
        self.assertEqual(report["url"], ov.URL)
        self.assertEqual(report["timestamp"], ov._date(self.version))
        self.assertRegex(report["sha256"], r"^[a-f0-9]{64}$")
        self.root["registry"] = {"manifest": [["unrelated"]]}
        self.out = self.out.parent / "again"
        self.assertEqual(self.fetch()[1], report)

    def test_tamper(self):
        files, _ = self.fetch()
        manifest = json.loads((self.out / "manifest.json").read_bytes())
        offset = manifest["proof"][0]["ranges"][1][0]
        path = files[0][0]
        with path.open("r+b") as f:
            f.seek(offset)
            first = f.read(1)
            f.seek(offset)
            f.write(bytes([first[0] ^ 1]))
        with self.assertRaisesRegex(ValueError, "摘要"):
            ov.open_snapshot(self.out)
        with path.open("r+b") as f:
            f.truncate(len(self.binary) - 1)
        with self.assertRaisesRegex(ValueError, "檔案大小"):
            ov.open_snapshot(self.out)

    def test_metadata_tamper(self):
        self.fetch()
        path = self.out / "manifest.json"
        data = json.loads(path.read_bytes())
        data["proof"][0]["groups"] = [0]
        path.write_bytes(ov._pack(data))
        with self.assertRaises(ValueError):
            ov.open_snapshot(self.out)

    def test_footer_and_symlinks(self):
        files, _ = self.fetch()
        path = files[0][0]
        relocated = path.with_suffix(".orig")
        path.rename(relocated)
        path.symlink_to(relocated.name)
        with self.assertRaisesRegex(ValueError, "檔案大小或路徑"):
            ov.open_snapshot(self.out)
        path.unlink()
        relocated.rename(path)
        with path.open("r+b") as f:
            f.seek(-9, 2)
            original = f.read(1)
            f.seek(-9, 2)
            f.write(bytes([original[0] ^ 1]))
        with self.assertRaisesRegex(ValueError, "尾段摘要"):
            ov.open_snapshot(self.out)

    def test_invalid_metadata(self):
        prop = self.item["properties"]
        footer = self.binary[-ov.FOOT :]
        with self.assertRaisesRegex(ValueError, "筆數"):
            ov._plan(footer, len(self.binary), dict(prop, num_row_groups=1))
        with self.assertRaisesRegex(ValueError, "尾碼"):
            ov._plan(footer[:-1] + b"2", len(self.binary), prop)
        self.root["links"][-1]["href"] = "https://example.org/catalog.json"
        with self.assertRaisesRegex(ValueError, "目錄不一致"):
            self.fetch()

    def test_no_overwrite(self):
        self.out.mkdir()
        self.fetch()
        with self.assertRaisesRegex(ValueError, "目的地"):
            self.fetch()

    def test_no_partial_publish(self):
        self.item["assets"]["aws"]["href"] = self.aws.replace("00001-", "00002-")
        with self.assertRaises(ValueError):
            self.fetch()
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.out.parent.iterdir()))

    def test_fail_closed(self):
        for url in (
            self.aws + "?file=foo",
            self.aws.replace("https:", "http:"),
            self.aws.replace(".com/", ".com.example/"),
            self.aws.replace("release/", "release/../"),
            self.aws.replace("type=place", "type=other"),
            self.aws + "\n",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                ov._get(url, (0, 4), 100)
        with self.assertRaises(ValueError):
            ov._NoRedirect().redirect_request(None, None, 302, "", None, self.aws)
        with self.assertRaises(ValueError):
            ov._json(b'{"x":1,"x":2}')
        self.collection["extent"]["spatial"]["bbox"].pop(0)
        with self.assertRaises(ValueError):
            ov._items(self.version, self.collection)

    def test_freshness(self):
        day = dt.datetime.now(dt.UTC).date()
        for offset in (-46, 1):
            with self.assertRaises(ValueError):
                ov._date((day + dt.timedelta(days=offset)).isoformat() + ".0")
        with self.assertRaises(ValueError):
            ov._date(self.version + "/..")

    def test_range_validation(self):
        for status, header, body in [
            (200, "bytes 0-3/100", b"PAR1"),
            (206, "bytes 1-4/100", b"PAR1"),
            (206, "bytes 0-3/101", b"PAR1"),
            (206, "bytes 0-3/100", b"PA"),
        ]:
            with (
                self.subTest(status=status, header=header),
                patch.object(ov.urllib.request, "build_opener") as opener,
            ):
                r = MagicMock(status=status, url=self.aws)
                r.headers = Message()
                r.headers["ETag"] = '"' + "a" * 32 + '"'
                r.headers["Content-Length"] = "4"
                r.headers["Content-Range"] = header
                r.read.return_value = body
                opener.return_value.open.return_value.__enter__.return_value = r
                with self.assertRaises(ValueError):
                    ov._get(self.aws, (0, 4), 100)


if __name__ == "__main__":
    unittest.main()
