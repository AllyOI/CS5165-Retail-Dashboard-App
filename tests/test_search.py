"""
Unit tests for Steps #3 and #4: Household #10 display, Household Data Search,
3-table SQL join, and strict multi-column sort order.
"""
from pathlib import Path
import tempfile
import unittest

import pandas as pd
from sqlalchemy import text

from app import create_app
from app.search import query_household

REPO_ROOT = Path(__file__).resolve().parent.parent
CLEAN_DIR = REPO_ROOT / "data" / "clean"
SCHEMA_SQL = REPO_ROOT / "database" / "schema.sql"


class TestHouseholdSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(cls._tmpdir.name) / "retail_test.db"
        cls.db_url = f"sqlite:///{db_path.as_posix()}"

        cls.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key",
                "DATABASE_URL": cls.db_url,
            }
        )
        engine = cls.app.config["DB_ENGINE"]

        # Apply the real project schema (strip comment lines before splitting on ;)
        no_comments = "\n".join(
            line for line in SCHEMA_SQL.read_text(encoding="utf-8").splitlines()
            if not line.strip().startswith("--")
        )
        with engine.begin() as conn:
            for stmt in no_comments.split(";"):
                cleaned = stmt.strip()
                if cleaned:
                    conn.execute(text(cleaned))

            # Load real cleaned CSV data for households 10 and 19 (plus a household with 0 tx)
            hh = pd.read_csv(CLEAN_DIR / "households.csv")
            tx = pd.read_csv(CLEAN_DIR / "transactions.csv")
            pr = pd.read_csv(CLEAN_DIR / "products.csv")

            sample_hshds = {10, 19}
            tx_sub = tx[tx["HSHD_NUM"].isin(sample_hshds)].copy()
            pr_sub = pr[pr["PRODUCT_NUM"].isin(tx_sub["PRODUCT_NUM"].unique())].copy()
            hh_sub = hh[hh["HSHD_NUM"].isin(sample_hshds)].copy()

            # Add an extra household with no transactions to test that edge case
            empty_hh = pd.DataFrame([{
                "HSHD_NUM": 999001, "LOYALTY_FLAG": "N", "AGE_RANGE": "25-34",
                "MARITAL_STATUS": "Single", "INCOME_RANGE": "50-74K",
                "HOMEOWNER_DESC": "Renter", "HSHD_COMPOSITION": "1 Adult",
                "HSHD_SIZE": "1", "CHILDREN": "0",
            }])
            hh_sub = pd.concat([hh_sub, empty_hh], ignore_index=True)

            hh_sub.to_sql("households", conn, if_exists="append", index=False)
            pr_sub.to_sql("products", conn, if_exists="append", index=False)
            tx_sub.to_sql("transactions", conn, if_exists="append", index=False)

    @classmethod
    def tearDownClass(cls):
        cls.app.config["DB_ENGINE"].dispose()
        cls._tmpdir.cleanup()

    def _logged_in_client(self):
        client = self.app.test_client()
        with client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["username"] = "elliot"
            sess["email"] = "elliot@uc.edu"
        return client

    def test_unauthenticated_household_10_redirects(self):
        client = self.app.test_client()
        res = client.get("/household/10")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers["Location"])

    def test_household_10_row_count_and_sort_order(self):
        data = query_household(self.app.config["DB_ENGINE"], 10)
        # docs/data_prep.md confirms Household 10 has exactly 137 joined rows
        self.assertEqual(data["row_count"], 137)
        self.assertIsNotNone(data["household"])

        sort_keys = [
            (
                int(r["HSHD_NUM"]),
                int(r["BASKET_NUM"]),
                str(r["PURCHASE_DATE"]),
                int(r["PRODUCT_NUM"]),
                str(r["DEPARTMENT"] or ""),
                str(r["COMMODITY"] or ""),
            )
            for r in data["rows"]
        ]
        self.assertEqual(sort_keys, sorted(sort_keys))

    def test_household_10_page_renders(self):
        client = self._logged_in_client()
        res = client.get("/household/10")
        body = res.get_data(as_text=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn("Household #10 Data", body)
        self.assertIn("Showing 137 of 137 rows", body)

    def test_search_get_and_post(self):
        client = self._logged_in_client()
        res_post = client.post("/search", data={"hshd_num": "10"})
        self.assertEqual(res_post.status_code, 302)
        self.assertIn("/search?hshd_num=10", res_post.headers["Location"])

        res_get = client.get("/search?hshd_num=10")
        body = res_get.get_data(as_text=True)
        self.assertEqual(res_get.status_code, 200)
        self.assertIn("Household #10 Summary", body)
        self.assertIn("Showing 137 of 137 rows", body)

    def test_search_invalid_and_missing_households(self):
        client = self._logged_in_client()

        bad = client.get("/search?hshd_num=abc")
        self.assertEqual(bad.status_code, 200)
        self.assertIn("not a valid household number", bad.get_data(as_text=True))

        missing = client.get("/search?hshd_num=999999")
        self.assertEqual(missing.status_code, 200)
        self.assertIn("No records found for HSHD_NUM = 999999", missing.get_data(as_text=True))

        no_tx = client.get("/search?hshd_num=999001")
        self.assertEqual(no_tx.status_code, 200)
        self.assertIn("has no transactions in this dataset", no_tx.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
