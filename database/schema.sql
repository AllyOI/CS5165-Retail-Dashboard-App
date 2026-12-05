-- Tables for the cleaned retail data. Works on Azure SQL Database and PostgreSQL.
-- (On PostgreSQL, DECIMAL and VARCHAR are fine as written; DATE is native on both.)

CREATE TABLE households (
    HSHD_NUM          INT PRIMARY KEY,
    LOYALTY_FLAG      VARCHAR(1),
    AGE_RANGE         VARCHAR(20),
    MARITAL_STATUS    VARCHAR(20),
    INCOME_RANGE      VARCHAR(20),
    HOMEOWNER_DESC    VARCHAR(20),
    HSHD_COMPOSITION  VARCHAR(30),
    HSHD_SIZE         VARCHAR(5),    -- has the value '5+', so kept as text
    CHILDREN          VARCHAR(5)     -- has the value '3+', so kept as text
);

CREATE TABLE products (
    PRODUCT_NUM           INT PRIMARY KEY,
    DEPARTMENT            VARCHAR(30),
    COMMODITY             VARCHAR(50),
    BRAND_TYPE            VARCHAR(10),
    NATURAL_ORGANIC_FLAG  VARCHAR(1)
);

-- No foreign keys: the upload page (requirement #5) may load files in any order.
CREATE TABLE transactions (
    BASKET_NUM     INT,
    HSHD_NUM       INT,
    PURCHASE_DATE  DATE,
    PRODUCT_NUM    INT,
    SPEND          DECIMAL(10, 2),   -- negative values are returns
    UNITS          INT,
    STORE_REGION   VARCHAR(10),
    WEEK_NUM       INT,
    YEAR           INT
);

CREATE INDEX ix_tx_hshd    ON transactions (HSHD_NUM, BASKET_NUM, PURCHASE_DATE);
CREATE INDEX ix_tx_product ON transactions (PRODUCT_NUM);
CREATE INDEX ix_tx_date    ON transactions (PURCHASE_DATE);

-- Requirement #3: household 10, joined and sorted as the assignment specifies.
-- For the search page (#4), replace 10 with a query parameter.
-- SELECT t.HSHD_NUM, t.BASKET_NUM, t.PURCHASE_DATE, t.PRODUCT_NUM,
--        p.DEPARTMENT, p.COMMODITY, t.SPEND, t.UNITS, t.STORE_REGION,
--        t.WEEK_NUM, t.YEAR, p.BRAND_TYPE, p.NATURAL_ORGANIC_FLAG,
--        h.LOYALTY_FLAG, h.AGE_RANGE, h.MARITAL_STATUS, h.INCOME_RANGE,
--        h.HOMEOWNER_DESC, h.HSHD_COMPOSITION, h.HSHD_SIZE, h.CHILDREN
-- FROM transactions t
-- JOIN households h ON h.HSHD_NUM = t.HSHD_NUM
-- JOIN products  p ON p.PRODUCT_NUM = t.PRODUCT_NUM
-- WHERE t.HSHD_NUM = 10
-- ORDER BY t.HSHD_NUM, t.BASKET_NUM, t.PURCHASE_DATE, t.PRODUCT_NUM,
--          p.DEPARTMENT, p.COMMODITY;
