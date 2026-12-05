# Data prep notes

## Raw file quirks
- Files: 400_households.csv, 400_products.csv, 400_transactions.csv (ignore the __MACOSX folder in the zip).
- Headers and values are padded with spaces; strip both.
- Missing values are the text "null".
- IDs have leading zeros ("0010"), so convert them to integers. Otherwise HSHD_NUM = 10 matches nothing.
- Dates look like 17-AUG-18 (format %d-%b-%y). The full range is 2018-08-17 to 2020-08-15.
- SPEND has 758 negative rows (returns) and UNITS has 482 rows at zero or below. These rows were kept.

## Column renames (raw -> clean)
- Households: L -> LOYALTY_FLAG, MARITAL -> MARITAL_STATUS, HOMEOWNER -> HOMEOWNER_DESC, HH_SIZE -> HSHD_SIZE
- Products: BRAND_TY -> BRAND_TYPE
- Transactions: PURCHASE_ -> PURCHASE_DATE, STORE_R -> STORE_REGION

## Filtered dataset (last 7 days of Aug-Dec)
- 84,609 transaction rows across 10 windows: Aug-Dec 2018 and Aug-Dec 2019. 2020 has no rows in these windows.
- There are no sales on Dec 25 (stores are closed), so the December windows effectively cover Dec 26-31.
- Household 10 has 137 joined rows.
- Every transaction matches a product and a household.
- HSHD_SIZE ('5+') and CHILDREN ('3+') are stored as text.