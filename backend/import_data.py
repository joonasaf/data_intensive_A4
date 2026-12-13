import argparse
import csv

from datetime import date, time
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.database import (
    SqlSessionLocal,
    mongo_collection,
)

from app.models import SalesTransaction


# ============================================================
# File locations
# ============================================================

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.parent

DATA_FILE = (
    PROJECT_DIR
    / "data"
    / "Sales_transactions_2022_2025_cleaned.csv"
)


# ============================================================
# Expected dataset sizes
# ============================================================

EXPECTED_TOTAL_RECORDS = 18000
EXPECTED_PARTITION_SIZE = 6000
EXPECTED_SQL_RECORDS = 12000
EXPECTED_MONGODB_RECORDS = 12000


# ============================================================
# Field definitions
# ============================================================

OPTIONAL_TEXT_FIELDS = {
    "Customer_Name",
    "Customer_Gender",
    "Product_Name",
    "Payment_Method",
    "Return_Reason",
    "Promotion_Code",
}

OPTIONAL_INTEGER_FIELDS = {
    "Customer_Age",
    "Delivery_Days",
    "Inventory_Level",
}

OPTIONAL_DECIMAL_FIELDS = {
    "Customer_Rating",
}

INTEGER_FIELDS = {
    "Customer_Age",
    "Quantity",
    "Delivery_Days",
    "Inventory_Level",
    "Order_Year",
}

DECIMAL_FIELDS = {
    "Unit_Price",
    "Discount_Percentage",
    "Sales_Amount",
    "Cost_Amount",
    "Profit",
    "Customer_Rating",
}

DATE_FIELDS = {
    "Order_Date",
}

TIME_FIELDS = {
    "Order_Time",
}

SYSTEM_FIELDS = {
    "Storage_Type",
    "Version",
}


# ============================================================
# Type conversion helpers
# ============================================================

def parse_integer(value: str | None) -> int | None:
    if value is None or value.strip() == "":
        return None

    number = Decimal(value.strip())

    if not number.is_finite():
        raise ValueError(
            f"Invalid integer value: {value}"
        )

    if number != number.to_integral_value():
        raise ValueError(
            f"Expected an integer, got: {value}"
        )

    return int(number)


def parse_decimal(value: str | None) -> Decimal | None:
    if value is None or value.strip() == "":
        return None

    number = Decimal(value.strip())

    if not number.is_finite():
        raise ValueError(
            f"Invalid decimal value: {value}"
        )

    return number


def parse_float(value: str | None) -> float | None:
    number = parse_decimal(value)

    if number is None:
        return None

    return float(number)


def parse_date(value: str) -> date:
    return date.fromisoformat(value.strip())


def parse_time(value: str) -> time:
    return time.fromisoformat(value.strip())


def empty_string_to_none(
    value: str | None,
) -> str | None:

    if value is None:
        return None

    stripped_value = value.strip()

    if stripped_value == "":
        return None

    return stripped_value

# ============================================================
# CSV column name conversion
# ============================================================

def to_csv_column_name(field_name: str) -> str:
    parts = field_name.split("_")

    return "_".join(
        part.upper() if part == "id"
        else part.capitalize()
        for part in parts
    )

# ============================================================
# CSV validation
# ============================================================

def validate_csv_file():
    if not DATA_FILE.exists():
        raise FileNotFoundError(
            "Transaction data file was not found: "
            f"{DATA_FILE}"
        )

    if not DATA_FILE.is_file():
        raise ValueError(
            "The configured data path is not a file: "
            f"{DATA_FILE}"
        )


def validate_csv_records(
    records: list[dict[str, str]],
):
    if len(records) != EXPECTED_TOTAL_RECORDS:
        raise ValueError(
            f"Expected {EXPECTED_TOTAL_RECORDS} records, "
            f"found {len(records)}."
        )

    transaction_ids = [
        record["Transaction_ID"]
        for record in records
    ]

    if len(set(transaction_ids)) != len(records):
        raise ValueError(
            "Transaction_ID values are not unique."
        )

    counts = {
        "SQL_ONLY": 0,
        "NOSQL_ONLY": 0,
        "SHARED": 0,
    }

    for record in records:
        storage_type = record["Storage_Type"]

        if storage_type not in counts:
            raise ValueError(
                f"Unknown Storage_Type: {storage_type}"
            )

        counts[storage_type] += 1

    for storage_type, count in counts.items():
        if count != EXPECTED_PARTITION_SIZE:
            raise ValueError(
                f"Incorrect {storage_type} partition size: "
                f"{count}"
            )

    print()
    print("CSV validation")
    print("--------------")
    print(f"Total records: {len(records)}")
    print(
        f"Unique transaction IDs: "
        f"{len(set(transaction_ids))}"
    )
    print(f"SQL_ONLY: {counts['SQL_ONLY']}")
    print(f"NOSQL_ONLY: {counts['NOSQL_ONLY']}")
    print(f"SHARED: {counts['SHARED']}")


# ============================================================
# CSV reading and partitioning
# ============================================================

def read_csv_records() -> list[dict[str, str]]:
    validate_csv_file()

    with DATA_FILE.open(
        "r",
        newline="",
        encoding="utf-8-sig",
    ) as csv_file:

        reader = csv.DictReader(csv_file)

        if not reader.fieldnames:
            raise ValueError(
                "CSV file does not contain headers."
            )

        required_columns = {
            column.name
            for column in SalesTransaction.__table__.columns
            if column.name not in {
                "storage_type",
                "version",
            }
        }

        csv_columns = set(reader.fieldnames)



        # Database fields use snake_case.
        # CSV fields use Pascal_Case.

        expected_csv_columns = {
            to_csv_column_name(name)
            for name in required_columns
        }

        missing_columns = (
            expected_csv_columns - csv_columns
        )

        if missing_columns:
            raise ValueError(
                "Missing CSV columns: "
                + ", ".join(sorted(missing_columns))
            )

        records = list(reader)

    if len(records) != EXPECTED_TOTAL_RECORDS:
        raise ValueError(
            f"Expected {EXPECTED_TOTAL_RECORDS} records, "
            f"found {len(records)}."
        )

    transaction_ids = [
        record["Transaction_ID"].strip()
        for record in records
    ]

    if any(not value for value in transaction_ids):
        raise ValueError(
            "Empty Transaction_ID found."
        )

    if len(set(transaction_ids)) != len(records):
        raise ValueError(
            "Duplicate Transaction_ID values found."
        )

    # Stable partitioning based on Transaction_ID.

    records.sort(
        key=lambda record: record["Transaction_ID"]
    )

    for index, record in enumerate(records):
        if index < EXPECTED_PARTITION_SIZE:
            record["Storage_Type"] = "SQL_ONLY"

        elif index < EXPECTED_PARTITION_SIZE * 2:
            record["Storage_Type"] = "NOSQL_ONLY"

        else:
            record["Storage_Type"] = "SHARED"

        record["Version"] = "1"

    validate_csv_records(records)

    return records


# ============================================================
# Shared record conversion
# ============================================================

def convert_csv_record(
    csv_record: dict[str, str],
    for_mongodb: bool = False,
) -> dict:

    converted = {}

    for column in SalesTransaction.__table__.columns:
        field_name = column.name

        if field_name == "transaction_id":
            csv_field = "Transaction_ID"

        elif field_name == "storage_type":
            csv_field = "Storage_Type"

        elif field_name == "version":
            csv_field = "Version"

        else:
            csv_field = to_csv_column_name(field_name)

        value = csv_record[csv_field]

        if field_name == "storage_type":
            converted[field_name] = value
            continue

        if field_name == "version":
            converted[field_name] = parse_integer(value)
            continue

        if csv_field in INTEGER_FIELDS:
            converted[field_name] = parse_integer(value)

        elif csv_field in DECIMAL_FIELDS:
            if for_mongodb:
                converted[field_name] = parse_float(value)
            else:
                converted[field_name] = parse_decimal(value)

        elif csv_field in DATE_FIELDS:
            if for_mongodb:
                converted[field_name] = value.strip()
            else:
                converted[field_name] = parse_date(value)

        elif csv_field in TIME_FIELDS:
            if for_mongodb:
                converted[field_name] = value.strip()
            else:
                converted[field_name] = parse_time(value)

        else:
            converted[field_name] = empty_string_to_none(
                value
            )

        if (
            converted[field_name] is None
            and csv_field not in OPTIONAL_TEXT_FIELDS
            and csv_field not in OPTIONAL_INTEGER_FIELDS
            and csv_field not in OPTIONAL_DECIMAL_FIELDS
        ):
            raise ValueError(
                f"Missing required value in {csv_field}, "
                f"Transaction_ID={csv_record['Transaction_ID']}"
            )

    return converted


# ============================================================
# PostgreSQL conversion
# ============================================================

def create_sql_record(
    csv_record: dict[str, str],
) -> SalesTransaction:

    converted = convert_csv_record(
        csv_record,
        for_mongodb=False,
    )

    return SalesTransaction(**converted)


# ============================================================
# MongoDB conversion
# ============================================================

def create_mongodb_document(
    csv_record: dict[str, str],
) -> dict:

    converted = convert_csv_record(
        csv_record,
        for_mongodb=True,
    )

    transaction_id = converted["transaction_id"]

    return {
        "_id": transaction_id,
        **converted,
    }


# ============================================================
# Prepare records before database changes
# ============================================================

def prepare_import(
    records: list[dict[str, str]],
):
    sql_records = []
    mongodb_documents = []

    counts = {
        "SQL_ONLY": 0,
        "NOSQL_ONLY": 0,
        "SHARED": 0,
    }

    for csv_record in records:
        storage_type = csv_record["Storage_Type"]

        if storage_type not in counts:
            raise ValueError(
                f"Unknown Storage_Type: {storage_type}"
            )

        counts[storage_type] += 1

        if storage_type in {"SQL_ONLY", "SHARED"}:
            sql_records.append(
                create_sql_record(csv_record)
            )

        if storage_type in {"NOSQL_ONLY", "SHARED"}:
            mongodb_documents.append(
                create_mongodb_document(csv_record)
            )

    if len(sql_records) != EXPECTED_SQL_RECORDS:
        raise ValueError(
            "Incorrect prepared PostgreSQL count."
        )

    if len(mongodb_documents) != EXPECTED_MONGODB_RECORDS:
        raise ValueError(
            "Incorrect prepared MongoDB count."
        )

    print()
    print("Import preparation")
    print("------------------")
    print(f"SQL_ONLY: {counts['SQL_ONLY']}")
    print(f"NOSQL_ONLY: {counts['NOSQL_ONLY']}")
    print(f"SHARED: {counts['SHARED']}")
    print(f"PostgreSQL records: {len(sql_records)}")
    print(f"MongoDB documents: {len(mongodb_documents)}")

    return sql_records, mongodb_documents


# ============================================================
# Existing data reset
# ============================================================

def clear_postgresql_data(database: Session):
    print("Clearing PostgreSQL data...")

    # No commit here. The caller controls the transaction.

    database.execute(
        delete(SalesTransaction)
    )


def clear_mongodb_data():
    print("Clearing MongoDB data...")

    mongo_collection.delete_many({})


# ============================================================
# Import
# ============================================================

def import_records(
    sql_records: list[SalesTransaction],
    mongodb_documents: list[dict],
):
    sql_database = SqlSessionLocal()

    try:
        # PostgreSQL changes remain uncommitted until
        # MongoDB has accepted its documents.

        clear_postgresql_data(sql_database)

        sql_database.add_all(sql_records)
        sql_database.flush()

        clear_mongodb_data()

        print("Writing documents to MongoDB...")

        # Batch inserts to avoid oversized requests.

        batch_size = 1000

        for start in range(
            0,
            len(mongodb_documents),
            batch_size,
        ):
            batch = mongodb_documents[
                start:start + batch_size
            ]

            mongo_collection.insert_many(
                batch,
                ordered=True,
            )

        print("Committing PostgreSQL records...")

        sql_database.commit()

        print()
        print("Import operations completed.")

    except Exception:
        sql_database.rollback()

        print()
        print(
            "Import failed. PostgreSQL transaction "
            "was rolled back."
        )
        print(
            "MongoDB changes may have been partially "
            "applied. Restore from backup if necessary."
        )

        raise

    finally:
        sql_database.close()


# ============================================================
# PostgreSQL validation
# ============================================================

def validate_postgresql():
    database = SqlSessionLocal()

    try:
        total_count = database.scalar(
            select(
                func.count(
                    SalesTransaction.transaction_id
                )
            )
        )

        sql_only_count = database.scalar(
            select(
                func.count(
                    SalesTransaction.transaction_id
                )
            ).where(
                SalesTransaction.storage_type == "SQL_ONLY"
            )
        )

        shared_count = database.scalar(
            select(
                func.count(
                    SalesTransaction.transaction_id
                )
            ).where(
                SalesTransaction.storage_type == "SHARED"
            )
        )

        return {
            "total": total_count or 0,
            "sql_only": sql_only_count or 0,
            "shared": shared_count or 0,
        }

    finally:
        database.close()


# ============================================================
# MongoDB validation
# ============================================================

def validate_mongodb():
    return {
        "total": mongo_collection.count_documents({}),
        "nosql_only": mongo_collection.count_documents({
            "storage_type": "NOSQL_ONLY",
        }),
        "shared": mongo_collection.count_documents({
            "storage_type": "SHARED",
        }),
    }


# ============================================================
# Shared replication validation
# ============================================================

def validate_shared_replication():
    sql_database = SqlSessionLocal()

    try:
        sql_shared_ids = set(
            sql_database.scalars(
                select(
                    SalesTransaction.transaction_id
                ).where(
                    SalesTransaction.storage_type == "SHARED"
                )
            ).all()
        )

    finally:
        sql_database.close()

    mongodb_shared_ids = {
        document["transaction_id"]
        for document in mongo_collection.find(
            {
                "storage_type": "SHARED",
            },
            {
                "_id": 0,
                "transaction_id": 1,
            },
        )
    }

    return {
        "sql_shared_count": len(sql_shared_ids),
        "mongodb_shared_count": len(mongodb_shared_ids),
        "missing_from_mongodb": (
            sql_shared_ids - mongodb_shared_ids
        ),
        "missing_from_postgresql": (
            mongodb_shared_ids - sql_shared_ids
        ),
    }


# ============================================================
# Import validation
# ============================================================

def print_validation_results():
    postgresql_result = validate_postgresql()
    mongodb_result = validate_mongodb()
    replication_result = validate_shared_replication()

    print()
    print("Database validation")
    print("-------------------")

    print()
    print("PostgreSQL")
    print(
        f" SQL_ONLY: "
        f"{postgresql_result['sql_only']}"
    )
    print(
        f" SHARED: "
        f"{postgresql_result['shared']}"
    )
    print(
        f" Total: "
        f"{postgresql_result['total']}"
    )

    print()
    print("MongoDB")
    print(
        f" NOSQL_ONLY: "
        f"{mongodb_result['nosql_only']}"
    )
    print(
        f" SHARED: "
        f"{mongodb_result['shared']}"
    )
    print(
        f" Total: "
        f"{mongodb_result['total']}"
    )

    print()
    print("Shared record validation")
    print(
        f" PostgreSQL SHARED: "
        f"{replication_result['sql_shared_count']}"
    )
    print(
        f" MongoDB SHARED: "
        f"{replication_result['mongodb_shared_count']}"
    )

    if (
        replication_result["missing_from_mongodb"]
        or replication_result["missing_from_postgresql"]
    ):
        raise ValueError(
            "Shared records do not match between "
            "PostgreSQL and MongoDB."
        )

    if postgresql_result["total"] != EXPECTED_SQL_RECORDS:
        raise ValueError(
            "Incorrect PostgreSQL record count."
        )

    if mongodb_result["total"] != EXPECTED_MONGODB_RECORDS:
        raise ValueError(
            "Incorrect MongoDB document count."
        )

    if (
        postgresql_result["sql_only"]
        != EXPECTED_PARTITION_SIZE
    ):
        raise ValueError(
            "Incorrect SQL_ONLY record count."
        )

    if (
        mongodb_result["nosql_only"]
        != EXPECTED_PARTITION_SIZE
    ):
        raise ValueError(
            "Incorrect NOSQL_ONLY document count."
        )

    if (
        postgresql_result["shared"]
        != EXPECTED_PARTITION_SIZE
    ):
        raise ValueError(
            "Incorrect PostgreSQL SHARED count."
        )

    if (
        mongodb_result["shared"]
        != EXPECTED_PARTITION_SIZE
    ):
        raise ValueError(
            "Incorrect MongoDB SHARED count."
        )

    print()
    print(
        "Database partition validation successful."
    )


# ============================================================
# Main
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Import sales transactions."
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the prepared data to databases.",
    )

    parser.add_argument(
        "--replace",
        action="store_true",
        help="Confirm replacement of existing database data.",
    )

    args = parser.parse_args()

    print("Starting data import")
    print("====================")
    print(f"Input file: {DATA_FILE}")

    records = read_csv_records()

    sql_records, mongodb_documents = prepare_import(
        records
    )

    if not args.apply:
        print()
        print("Validation successful.")
        print("No database changes were made.")
        return

    if not args.replace:
        parser.error(
            "Database import requires both "
            "--apply and --replace."
        )

    import_records(
        sql_records,
        mongodb_documents,
    )

    print_validation_results()

    print()
    print("Data import completed successfully.")


if __name__ == "__main__":
    main()