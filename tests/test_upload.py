"""
End-to-end tests for Step #5: CSV Data Upload (clean + raw AnalyticsIQ formats,
append/upsert, replace, validation) and immediate searchability on Step #4 (/search).
"""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from sqlalchemy import text

from app import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_SQL = REPO_ROOT / "database" / "schema.sql"


class TestDataUpload(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "upload_test.db"
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key",
                "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
            }
        )
        engine = self.app.config["DB_ENGINE"]
        no_comments = "\n".join(
            line for line in SCHEMA_SQL.read_text(encoding="utf-8").splitlines()
            if not line.strip().startswith("--")
        )
        with engine.begin() as conn:
            for stmt in no_comments.split(";"):
                cleaned = stmt.strip()
                if cleaned:
                    conn.execute(text(cleaned))

        self.client = self.app.test_client()
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["username"] = "elliot"
            sess["email"] = "elliot@uc.edu"

    def tearDown(self):
        self.app.config["DB_ENGINE"].dispose()
        self._tmpdir.cleanup()

    def test_upload_requires_login(self):
        anon = self.app.test_client()
        res = anon.get("/upload")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers["Location"])

    def test_upload_validation_errors(self):
        # No file selected
        res = self.client.post("/upload", data={"mode": "append"})
        self.assertEqual(res.status_code, 200)
        self.assertIn("Please select at least one CSV file", res.get_data(as_text=True))

        # Wrong extension
        res2 = self.client.post(
            "/upload",
            data={"households_file": (BytesIO(b"abc"), "notes.txt"), "mode": "append"},
            content_type="multipart/form-data",
        )
        self.assertIn("only .csv files are supported", res2.get_data(as_text=True))

        # Missing required columns
        res3 = self.client.post(
            "/upload",
            data={"products_file": (BytesIO(b"PRODUCT_NUM,WRONG_COL\n1,X\n"), "bad.csv"), "mode": "append"},
            content_type="multipart/form-data",
        )
        self.assertIn("Missing required column(s)", res3.get_data(as_text=True))

    def test_upload_clean_csvs_and_search_immediately(self):
        hh_csv = (
            "HSHD_NUM,LOYALTY_FLAG,AGE_RANGE,MARITAL_STATUS,INCOME_RANGE,HOMEOWNER_DESC,HSHD_COMPOSITION,HSHD_SIZE,CHILDREN\n"
            "7777,Y,35-44,Married,75-99K,Homeowner,2 Adults Kids,4,2\n"
        ).encode("utf-8")
        pr_csv = (
            "PRODUCT_NUM,DEPARTMENT,COMMODITY,BRAND_TYPE,NATURAL_ORGANIC_FLAG\n"
            "90001,FOOD,ORGANIC APPLES,NATIONAL,Y\n"
            "90002,BEVERAGES,SPARKLING WATER,PRIVATE,N\n"
        ).encode("utf-8")
        tx_csv = (
            "BASKET_NUM,HSHD_NUM,PURCHASE_DATE,PRODUCT_NUM,SPEND,UNITS,STORE_REGION,WEEK_NUM,YEAR\n"
            "5001,7777,2019-12-28,90002,3.50,2,EAST,52,2019\n"
            "5001,7777,2019-12-28,90001,6.25,1,EAST,52,2019\n"
        ).encode("utf-8")

        res = self.client.post(
            "/upload",
            data={
                "mode": "append",
                "households_file": (BytesIO(hh_csv), "households.csv"),
                "products_file": (BytesIO(pr_csv), "products.csv"),
                "transactions_file": (BytesIO(tx_csv), "transactions.csv"),
            },
            content_type="multipart/form-data",
        )
        body = res.get_data(as_text=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn("Data Loaded Successfully", body)
        self.assertIn("Search HSHD #7777", body)

        # Immediately search newly uploaded household on Step #4 page
        search_res = self.client.get("/search?hshd_num=7777")
        sbody = search_res.get_data(as_text=True)
        self.assertEqual(search_res.status_code, 200)
        self.assertIn("Showing 2 of 2 rows", sbody)
        self.assertIn("ORGANIC APPLES", sbody)
        self.assertIn("SPARKLING WATER", sbody)
        # Verify sort order: PRODUCT_NUM 90001 appears before 90002 even though CSV had 90002 first
        self.assertLess(sbody.index("ORGANIC APPLES"), sbody.index("SPARKLING WATER"))

    def test_upload_raw_analyticsiq_format_and_upsert(self):
        # Raw padded headers, leading zeros, literal 'null', %d-%b-%y date
        hh_raw = (
            " HSHD_NUM , L , AGE_RANGE , MARITAL , INCOME_RANGE , HOMEOWNER , HSHD_COMPOSITION , HH_SIZE , CHILDREN \n"
            " 008888 , Y , 45-54 , null , 100-124K , Homeowner , 2 Adults , 2 , 0 \n"
        ).encode("utf-8")
        pr_raw = (
            " PRODUCT_NUM , DEPARTMENT , COMMODITY , BRAND_TY , NATURAL_ORGANIC_FLAG \n"
            " 009100 , FOOD , COFFEE BEANS , NATIONAL , N \n"
        ).encode("utf-8")
        tx_raw = (
            " BASKET_NUM , HSHD_NUM , PURCHASE_ , PRODUCT_NUM , SPEND , UNITS , STORE_R , WEEK_NUM , YEAR \n"
            " 6001 , 008888 , 29-NOV-19 , 009100 , 11.99 , 1 , WEST , 48 , 2019 \n"
        ).encode("utf-8")

        res = self.client.post(
            "/upload",
            data={
                "mode": "append",
                "households_file": (BytesIO(hh_raw), "400_households.csv"),
                "products_file": (BytesIO(pr_raw), "400_products.csv"),
                "transactions_file": (BytesIO(tx_raw), "400_transactions.csv"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("Data Loaded Successfully", res.get_data(as_text=True))

        # Verify searchable as integer 8888
        s1 = self.client.get("/search?hshd_num=8888")
        self.assertIn("COFFEE BEANS", s1.get_data(as_text=True))
        self.assertIn("100-124K", s1.get_data(as_text=True))

        # Re-upload same HSHD_NUM 8888 in append mode with updated income -> should upsert without PK crash
        hh_update = (
            "HSHD_NUM,LOYALTY_FLAG,AGE_RANGE,MARITAL_STATUS,INCOME_RANGE,HOMEOWNER_DESC,HSHD_COMPOSITION,HSHD_SIZE,CHILDREN\n"
            "8888,Y,45-54,Married,150K+,Homeowner,2 Adults,2,0\n"
        ).encode("utf-8")
        res_upd = self.client.post(
            "/upload",
            data={"mode": "append", "households_file": (BytesIO(hh_update), "households_upd.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_upd.status_code, 200)
        self.assertIn("Data Loaded Successfully", res_upd.get_data(as_text=True))

        s2 = self.client.get("/search?hshd_num=8888")
        self.assertIn("150K+", s2.get_data(as_text=True))

        # Replace mode clears prior transactions
        tx_replace = (
            "BASKET_NUM,HSHD_NUM,PURCHASE_DATE,PRODUCT_NUM,SPEND,UNITS,STORE_REGION,WEEK_NUM,YEAR\n"
            "7001,8888,2019-12-30,9100,4.50,1,SOUTH,52,2019\n"
        ).encode("utf-8")
        res_rep = self.client.post(
            "/upload",
            data={"mode": "replace", "transactions_file": (BytesIO(tx_replace), "tx_replace.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_rep.status_code, 200)
        s3 = self.client.get("/search?hshd_num=8888")
        self.assertIn("Showing 1 of 1 rows", s3.get_data(as_text=True))
        self.assertIn("7001", s3.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
