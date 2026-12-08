"""
Defines the expected structure of the retail sales CSV.
"""

EXPECTED_COLUMNS = [
    "transaction_id",
    "sale_date",
    "product_id",
    "product_category",
    "store_id",
    "quantity",
    "unit_price",
    "discount_amount",
    "sales_amount",
]

REQUIRED_COLUMNS = EXPECTED_COLUMNS.copy()