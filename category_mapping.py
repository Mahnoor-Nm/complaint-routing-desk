"""
Map the 18 original CFPB product labels to CFPB's 9 current products.

Source: CFPB, "Summary of product and sub-product changes",
effective 24 April 2017:
https://files.consumerfinance.gov/f/documents/201704_cfpb_Summary_of_Product_and_Sub-product_Changes.pdf

All other rows follow CFPB's published crosswalk. Four rows are
judgment-based decisions (marked JUDGMENT-BASED in NOTES): legacy
Virtual currency, and three sub-products CFPB dropped. They were
decided from CFPB's document and training-data sub-product counts,
never from the held-out evaluation complaints.

The original "Product" label is never changed. This module only adds
a separate normalized label. Three original products are split using
CFPB's own "Sub-product" field (not the complaint text):
Consumer Loan, Other financial service and Prepaid card.

Run `python category_mapping.py` to write category_mapping.csv.
"""

import pandas as pd


DEBT = "Debt collection"
MORTGAGE = "Mortgage"
STUDENT = "Student loan"
CREDIT_REPORTING = "Credit reporting, credit repair services, or other personal consumer reports"
CARD = "Credit card or prepaid card"
BANK = "Checking or savings account"
VEHICLE = "Vehicle loan or lease"
PAYDAY = "Payday loan, title loan, or personal loan"
MONEY = "Money transfer, virtual currency, or money service"

NORMALIZED_CATEGORIES = [
    BANK, CARD, CREDIT_REPORTING, DEBT, MONEY, MORTGAGE, PAYDAY, STUDENT, VEHICLE,
]

# Original products that map to one normalized product.
PRODUCT_MAP = {
    "Debt collection": DEBT,
    "Mortgage": MORTGAGE,
    "Student loan": STUDENT,
    "Credit reporting": CREDIT_REPORTING,
    CREDIT_REPORTING: CREDIT_REPORTING,
    "Credit card": CARD,
    CARD: CARD,
    "Bank account or service": BANK,
    BANK: BANK,
    "Payday loan": PAYDAY,
    PAYDAY: PAYDAY,
    VEHICLE: VEHICLE,
    "Money transfers": MONEY,
    "Virtual currency": MONEY,
    MONEY: MONEY,
}

# Original products split by CFPB sub-product.
# (product, sub-product) -> normalized product; "*" = any other sub-product.
SUB_PRODUCT_MAP = {
    ("Consumer Loan", "Vehicle loan"): VEHICLE,
    ("Consumer Loan", "Vehicle lease"): VEHICLE,
    ("Consumer Loan", "Installment loan"): PAYDAY,
    ("Consumer Loan", "Title loan"): PAYDAY,
    ("Consumer Loan", "Pawn loan"): PAYDAY,
    ("Consumer Loan", "Personal line of credit"): PAYDAY,
    ("Other financial service", "Credit repair"): CREDIT_REPORTING,
    ("Other financial service", "*"): MONEY,
    ("Prepaid card", "Mobile wallet"): MONEY,
    ("Prepaid card", "*"): CARD,
}

NOTES = {
    "Virtual currency": "JUDGMENT-BASED (not an official CFPB mapping): CFPB names no "
                        "legacy product for its new 'Virtual currency' sub-product; "
                        "mapped by meaning to the product that now holds virtual currency.",
    ("Bank account or service", "Cashing a check without an account"):
        "JUDGMENT-BASED (not an official CFPB mapping): CFPB dropped this "
        "sub-product without a new home; kept with its parent product "
        "(alternative: money services, since it involves check cashing).",
    ("Prepaid card", "Other special purpose card"):
        "JUDGMENT-BASED (not an official CFPB mapping): CFPB dropped this "
        "sub-product without a new home; kept with its parent product.",
    ("Prepaid card", "Transit card"):
        "JUDGMENT-BASED (not an official CFPB mapping): CFPB dropped this "
        "sub-product without a new home; kept with its parent product.",
}


def normalize_product(product, sub_product=None):
    """Return the normalized (current CFPB) product for one complaint."""
    if product in PRODUCT_MAP:
        return PRODUCT_MAP[product]
    if (product, sub_product) in SUB_PRODUCT_MAP:
        return SUB_PRODUCT_MAP[(product, sub_product)]
    if (product, "*") in SUB_PRODUCT_MAP:
        return SUB_PRODUCT_MAP[(product, "*")]
    raise ValueError(f"No mapping for product={product!r}, sub-product={sub_product!r}")


def add_normalized_column(df, product_col="Product", sub_col="Sub-product",
                          new_col="Normalized product"):
    """Add a normalized label column. The original column is not changed."""
    df = df.copy()
    df[new_col] = [
        normalize_product(p, s if isinstance(s, str) else None)
        for p, s in zip(df[product_col], df[sub_col])
    ]
    return df


def mapping_table():
    rows = []
    for product, target in PRODUCT_MAP.items():
        rows.append({"Original product": product, "Sub-product": "(all)",
                     "Normalized product": target,
                     "Note": NOTES.get(product, "CFPB crosswalk" if product != target else "Unchanged / current name")})
    for (product, sub), target in SUB_PRODUCT_MAP.items():
        rows.append({"Original product": product,
                     "Sub-product": "(all others)" if sub == "*" else sub,
                     "Normalized product": target, "Note": "CFPB crosswalk"})
    for key, note in NOTES.items():
        if isinstance(key, tuple):
            rows.append({"Original product": key[0], "Sub-product": key[1],
                         "Normalized product": normalize_product(*key), "Note": note})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    table = mapping_table()
    table.to_csv("category_mapping.csv", index=False)
    print(table.to_string(index=False))
    print("\nSaved to category_mapping.csv")
