import re

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session

from app.database import mongo_collection
from app.models import SalesTransaction


# ============================================================
# Constants
# ============================================================

DEFAULT_LIMIT = 50
MAX_LIMIT = 500


# ============================================================
# Helpers
# ============================================================

def normalize_limit(limit: int) -> int:
    try:
        numeric_limit = int(limit)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT

    if numeric_limit < 1:
        return DEFAULT_LIMIT

    return min(numeric_limit, MAX_LIMIT)


def normalize_offset(offset: int) -> int:
    try:
        numeric_offset = int(offset)
    except (TypeError, ValueError):
        return 0

    return max(numeric_offset, 0)


def create_page(
    items: list,
    total: int,
    limit: int,
    offset: int,
) -> dict:
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


# ============================================================
# PostgreSQL record conversion
# ============================================================

def sql_record_to_dict(
    record: SalesTransaction,
) -> dict:
    return {
        "transaction_id": record.transaction_id,
        "order_id": record.order_id,
        "customer_id": record.customer_id,
        "customer_name": record.customer_name,
        "customer_age": record.customer_age,
        "customer_gender": record.customer_gender,
        "customer_segment": record.customer_segment,
        "order_date": record.order_date.isoformat(),
        "order_time": record.order_time.isoformat(),
        "sales_channel": record.sales_channel,
        "store_id": record.store_id,
        "store_name": record.store_name,
        "country": record.country,
        "region": record.region,
        "city": record.city,
        "product_id": record.product_id,
        "product_name": record.product_name,
        "product_category": record.product_category,
        "product_subcategory": record.product_subcategory,
        "quantity": record.quantity,
        "unit_price": float(record.unit_price),
        "discount_percentage": float(
            record.discount_percentage
        ),
        "sales_amount": float(record.sales_amount),
        "cost_amount": float(record.cost_amount),
        "profit": float(record.profit),
        "payment_method": record.payment_method,
        "order_status": record.order_status,
        "shipping_method": record.shipping_method,
        "delivery_days": record.delivery_days,
        "return_flag": record.return_flag,
        "return_reason": record.return_reason,
        "sales_representative": record.sales_representative,
        "promotion_code": record.promotion_code,
        "customer_rating": (
            float(record.customer_rating)
            if record.customer_rating is not None
            else None
        ),
        "inventory_level": record.inventory_level,
        "order_year": record.order_year,
        "storage_type": record.storage_type,
        "version": record.version,
    }


# ============================================================
# MongoDB document conversion
# ============================================================

def mongodb_document_to_dict(
    document: dict,
) -> dict:
    result = dict(document)
    result.pop("_id", None)

    return result


# ============================================================
# PostgreSQL search conditions
# ============================================================

def build_sql_search_condition(
    search_term: str,
):
    cleaned_search_term = search_term.strip()

    if not cleaned_search_term:
        return None

    search_pattern = f"%{cleaned_search_term}%"

    text_fields = [
        SalesTransaction.transaction_id,
        SalesTransaction.order_id,
        SalesTransaction.customer_id,
        SalesTransaction.customer_name,
        SalesTransaction.customer_gender,
        SalesTransaction.customer_segment,
        SalesTransaction.sales_channel,
        SalesTransaction.store_id,
        SalesTransaction.store_name,
        SalesTransaction.country,
        SalesTransaction.region,
        SalesTransaction.city,
        SalesTransaction.product_id,
        SalesTransaction.product_name,
        SalesTransaction.product_category,
        SalesTransaction.product_subcategory,
        SalesTransaction.payment_method,
        SalesTransaction.order_status,
        SalesTransaction.shipping_method,
        SalesTransaction.return_flag,
        SalesTransaction.return_reason,
        SalesTransaction.sales_representative,
        SalesTransaction.promotion_code,
        SalesTransaction.storage_type,
    ]

    numeric_and_date_fields = [
        SalesTransaction.customer_age,
        SalesTransaction.quantity,
        SalesTransaction.unit_price,
        SalesTransaction.discount_percentage,
        SalesTransaction.sales_amount,
        SalesTransaction.cost_amount,
        SalesTransaction.profit,
        SalesTransaction.delivery_days,
        SalesTransaction.customer_rating,
        SalesTransaction.inventory_level,
        SalesTransaction.order_year,
        SalesTransaction.order_date,
        SalesTransaction.order_time,
    ]

    conditions = [
        field.ilike(search_pattern)
        for field in text_fields
    ]

    conditions.extend(
        cast(field, String).ilike(search_pattern)
        for field in numeric_and_date_fields
    )

    return or_(*conditions)


# ============================================================
# PostgreSQL search
# ============================================================

def search_postgresql(
    database: Session,
    search_term: str = "",
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> dict:
    safe_limit = normalize_limit(limit)
    safe_offset = normalize_offset(offset)

    condition = build_sql_search_condition(
        search_term
    )

    count_statement = select(
        func.count()
    ).select_from(
        SalesTransaction
    )

    statement = select(
        SalesTransaction
    )

    if condition is not None:
        count_statement = count_statement.where(
            condition
        )

        statement = statement.where(
            condition
        )

    total = database.scalar(
        count_statement
    ) or 0

    statement = (
        statement
        .order_by(
            SalesTransaction.transaction_id
        )
        .offset(safe_offset)
        .limit(safe_limit)
    )

    records = database.scalars(
        statement
    ).all()

    results = []

    for record in records:
        result = sql_record_to_dict(record)
        result["source"] = "SQL"
        results.append(result)

    return create_page(
        items=results,
        total=total,
        limit=safe_limit,
        offset=safe_offset,
    )


# ============================================================
# MongoDB search query
# ============================================================

def build_mongodb_query(
    search_term: str,
) -> dict:
    cleaned_search_term = search_term.strip()

    if not cleaned_search_term:
        return {}

    escaped_search_term = re.escape(
        cleaned_search_term
    )

    regex_query = {
        "$regex": escaped_search_term,
        "$options": "i",
    }

    text_fields = [
        "transaction_id",
        "order_id",
        "customer_id",
        "customer_name",
        "customer_gender",
        "customer_segment",
        "order_date",
        "order_time",
        "sales_channel",
        "store_id",
        "store_name",
        "country",
        "region",
        "city",
        "product_id",
        "product_name",
        "product_category",
        "product_subcategory",
        "payment_method",
        "order_status",
        "shipping_method",
        "return_flag",
        "return_reason",
        "sales_representative",
        "promotion_code",
        "storage_type",
    ]

    search_conditions = [
        {field: regex_query}
        for field in text_fields
    ]

    try:
        numeric_value = float(
            cleaned_search_term
        )

        numeric_fields = [
            "unit_price",
            "discount_percentage",
            "sales_amount",
            "cost_amount",
            "profit",
            "customer_rating",
        ]

        for field in numeric_fields:
            search_conditions.append({
                field: numeric_value
            })

        if numeric_value.is_integer():
            integer_value = int(
                numeric_value
            )

            integer_fields = [
                "customer_age",
                "quantity",
                "delivery_days",
                "inventory_level",
                "order_year",
                "version",
            ]

            for field in integer_fields:
                search_conditions.append({
                    field: integer_value
                })

    except (ValueError, OverflowError):
        pass

    return {
        "$or": search_conditions
    }


# ============================================================
# MongoDB search
# ============================================================

def search_mongodb(
    search_term: str = "",
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> dict:
    safe_limit = normalize_limit(limit)
    safe_offset = normalize_offset(offset)

    mongo_query = build_mongodb_query(
        search_term
    )

    total = mongo_collection.count_documents(
        mongo_query
    )

    cursor = (
        mongo_collection
        .find(mongo_query)
        .sort("transaction_id", 1)
        .skip(safe_offset)
        .limit(safe_limit)
    )

    results = []

    for document in cursor:
        result = mongodb_document_to_dict(
            document
        )

        result["source"] = "NoSQL"
        results.append(result)

    return create_page(
        items=results,
        total=total,
        limit=safe_limit,
        offset=safe_offset,
    )


# ============================================================
# Combined search
# ============================================================

def search_all_databases(
    database: Session,
    search_term: str = "",
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> dict:
    safe_limit = normalize_limit(limit)
    safe_offset = normalize_offset(offset)

    # --------------------------------------------------------
    # PostgreSQL query
    # --------------------------------------------------------

    sql_condition = build_sql_search_condition(
        search_term
    )

    sql_statement = select(
        SalesTransaction
    )

    if sql_condition is not None:
        sql_statement = sql_statement.where(
            sql_condition
        )

    sql_statement = sql_statement.order_by(
        SalesTransaction.transaction_id
    )

    sql_records = database.scalars(
        sql_statement
    ).all()

    # --------------------------------------------------------
    # MongoDB query
    # --------------------------------------------------------

    mongo_query = build_mongodb_query(
        search_term
    )

    mongodb_cursor = (
        mongo_collection
        .find(mongo_query)
        .sort("transaction_id", 1)
    )

    # --------------------------------------------------------
    # Combine records
    # --------------------------------------------------------

    combined_records = {}

    for record in sql_records:
        result = sql_record_to_dict(
            record
        )

        result["source"] = "SQL"

        combined_records[
            result["transaction_id"]
        ] = result

    for document in mongodb_cursor:
        mongo_record = mongodb_document_to_dict(
            document
        )

        transaction_id = mongo_record[
            "transaction_id"
        ]

        if transaction_id in combined_records:
            sql_record = combined_records[
                transaction_id
            ]

            sql_record["source"] = (
                "SQL + NoSQL"
            )

            sql_record["sql_version"] = (
                sql_record.get("version")
            )

            sql_record["nosql_version"] = (
                mongo_record.get("version")
            )

            if (
                sql_record["sql_version"]
                == sql_record["nosql_version"]
            ):
                sql_record[
                    "replication_status"
                ] = "SYNCED"

            else:
                sql_record[
                    "replication_status"
                ] = "VERSION_MISMATCH"

        else:
            mongo_record["source"] = "NoSQL"

            combined_records[
                transaction_id
            ] = mongo_record

    # --------------------------------------------------------
    # Sort unique records
    # --------------------------------------------------------

    sorted_records = sorted(
        combined_records.values(),
        key=lambda record: record["transaction_id"]
    )

    # Total is calculated before pagination.

    total = len(sorted_records)

    # --------------------------------------------------------
    # Pagination
    # --------------------------------------------------------

    paginated_records = sorted_records[
        safe_offset:safe_offset + safe_limit
    ]

    return create_page(
        items=paginated_records,
        total=total,
        limit=safe_limit,
        offset=safe_offset,
    )


# ============================================================
# Generic source selector
# ============================================================

def search_records(
    source: str,
    database: Session,
    search_term: str = "",
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> dict:
    normalized_source = (
        source.strip().lower()
    )

    if normalized_source == "sql":
        return search_postgresql(
            database=database,
            search_term=search_term,
            limit=limit,
            offset=offset,
        )

    if normalized_source in {
        "nosql",
        "mongodb",
        "mongo",
    }:
        return search_mongodb(
            search_term=search_term,
            limit=limit,
            offset=offset,
        )

    if normalized_source in {
        "all",
        "both",
    }:
        return search_all_databases(
            database=database,
            search_term=search_term,
            limit=limit,
            offset=offset,
        )

    raise ValueError(
        "Unknown search source. "
        "Expected one of: all, sql, nosql."
    )