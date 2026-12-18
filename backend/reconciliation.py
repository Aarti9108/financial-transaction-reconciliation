
from collections import Counter
from decimal import Decimal
from datetime import datetime, timezone

def as_utc(value):
    if value is None:
        return None

    if isinstance(value, str):
        value = datetime.fromisoformat(value)

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)

    return value


def normalize_date(value):
    timestamp = as_utc(value)
    return timestamp.date() if timestamp is not None else None


def snapshot(record):
    # JSON numbers cannot reliably preserve fixed-point monetary values.
    return {
        "source": record["source"],
        "transaction_id": record["transaction_id"],
        "amount": str(record["amount"]),
        "currency": record["currency"],
        "status": record["status"],
        "transaction_date": as_utc(record["transaction_date"]).isoformat(),
    }


def reconcile_transactions(source_a, source_b, *, include_details=False):
    results = []

    # Step 1: Count transaction references
    counts_a = Counter(
        txn["transaction_reference"] for txn in source_a
    )
    counts_b = Counter(
        txn["transaction_reference"] for txn in source_b
    )

    # Step 2: Group transactions by reference
    transactions_a = {}
    transactions_b = {}

    for txn in source_a:
        reference = txn["transaction_reference"]
        transactions_a.setdefault(reference, []).append(txn)

    for txn in source_b:
        reference = txn["transaction_reference"]
        transactions_b.setdefault(reference, []).append(txn)

    # Step 3: Collect all references
    all_references = set(transactions_a) | set(transactions_b)

    # Step 4: Reconcile each reference
    for reference in sorted(all_references):
        records_a = transactions_a.get(reference, [])
        records_b = transactions_b.get(reference, [])

        if counts_a[reference] > 1 or counts_b[reference] > 1:
            status = "DUPLICATE_TRANSACTION"

        elif not records_a:
            status = "MISSING_IN_SOURCE_A"

        elif not records_b:
            status = "MISSING_IN_SOURCE_B"

        else:
            txn_a = records_a[0]
            txn_b = records_b[0]

            if txn_a.get("currency", "INR") != txn_b.get("currency", "INR"):
                status = "CURRENCY_MISMATCH"

            elif Decimal(str(txn_a["amount"])) != Decimal(str(txn_b["amount"])):
                 status = "AMOUNT_MISMATCH"

            elif txn_a["status"] != txn_b["status"]:
                status = "STATUS_MISMATCH"

            elif (
                normalize_date(txn_a.get("transaction_date"))
                != normalize_date(txn_b.get("transaction_date"))
            ):
              status = "DATE_MISMATCH"

            else:
                status = "MATCHED"

        # Step 5: Save the result
        result = {"transaction_reference": reference, "status": status}
        if include_details:
            result["details"] = {
                "source_a_count": len(records_a),
                "source_b_count": len(records_b),
                "source_a": [snapshot(record) for record in records_a],
                "source_b": [snapshot(record) for record in records_b],
            }
        results.append(result)

    return results
