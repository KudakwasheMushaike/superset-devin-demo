# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.

from typing import Any
from unittest.mock import MagicMock

from sqlalchemy.engine.url import make_url
from sqlalchemy.orm.session import Session

from superset.databases.utils import (
    get_col_type,
    get_foreign_keys_metadata,
    get_indexes_metadata,
    get_table_metadata,
    make_url_safe,
)
from superset.sql.parse import Table


def test_make_url_safe_string(session: Session) -> None:
    """
    Test converting a string to a safe uri
    """
    uri_string = "postgresql+psycopg2://superset:***@127.0.0.1:5432/superset"
    uri_safe = make_url_safe(uri_string)
    assert str(uri_safe) == uri_string
    assert uri_safe == make_url(uri_string)


def test_make_url_safe_url(session: Session) -> None:
    """
    Test converting a url to a safe uri
    """
    uri = make_url("postgresql+psycopg2://superset:***@127.0.0.1:5432/superset")
    uri_safe = make_url_safe(uri)
    assert uri_safe == uri


def test_get_foreign_keys_metadata_renames_columns() -> None:
    database = MagicMock()
    database.get_foreign_keys.return_value = [
        {
            "name": "fk_user_id",
            "constrained_columns": ["user_id"],
            "referred_table": "users",
            "referred_columns": ["id"],
            "referred_schema": "public",
            "options": {},
        }
    ]
    table = Table(table="orders", schema="public")

    result = get_foreign_keys_metadata(database, table)

    assert len(result) == 1
    assert result[0]["column_names"] == ["user_id"]
    assert "constrained_columns" not in result[0]
    assert result[0]["type"] == "fk"


def test_get_foreign_keys_metadata_empty_list() -> None:
    database = MagicMock()
    database.get_foreign_keys.return_value = []
    table = Table(table="orders", schema="public")

    result = get_foreign_keys_metadata(database, table)

    assert result == []


def test_get_foreign_keys_metadata_multiple_keys() -> None:
    database = MagicMock()
    database.get_foreign_keys.return_value = [
        {
            "name": "fk_user_id",
            "constrained_columns": ["user_id"],
            "referred_table": "users",
            "referred_columns": ["id"],
            "referred_schema": "public",
            "options": {},
        },
        {
            "name": "fk_product_id",
            "constrained_columns": ["product_id"],
            "referred_table": "products",
            "referred_columns": ["id"],
            "referred_schema": "public",
            "options": {},
        },
    ]
    table = Table(table="order_items", schema="public")

    result = get_foreign_keys_metadata(database, table)

    assert len(result) == 2
    assert result[0]["column_names"] == ["user_id"]
    assert result[0]["type"] == "fk"
    assert result[1]["column_names"] == ["product_id"]
    assert result[1]["type"] == "fk"


def test_get_indexes_metadata_adds_type() -> None:
    database = MagicMock()
    database.get_indexes.return_value = [
        {
            "name": "idx_user_email",
            "column_names": ["email"],
            "unique": True,
        }
    ]
    table = Table(table="users", schema="public")

    result = get_indexes_metadata(database, table)

    assert len(result) == 1
    assert result[0]["type"] == "index"
    assert result[0]["name"] == "idx_user_email"
    assert result[0]["column_names"] == ["email"]


def test_get_indexes_metadata_empty_list() -> None:
    database = MagicMock()
    database.get_indexes.return_value = []
    table = Table(table="users", schema="public")

    result = get_indexes_metadata(database, table)

    assert result == []


def test_get_indexes_metadata_multiple_indexes() -> None:
    database = MagicMock()
    database.get_indexes.return_value = [
        {
            "name": "idx_email",
            "column_names": ["email"],
            "unique": True,
        },
        {
            "name": "idx_created_at",
            "column_names": ["created_at"],
            "unique": False,
        },
    ]
    table = Table(table="users", schema="public")

    result = get_indexes_metadata(database, table)

    assert len(result) == 2
    assert result[0]["type"] == "index"
    assert result[1]["type"] == "index"


def test_get_col_type_normal_stringification() -> None:
    col = {"type": MagicMock(__str__=lambda self: "VARCHAR(255)")}

    result = get_col_type(col)

    assert result == "VARCHAR(255)"


def test_get_col_type_fallback_on_exception() -> None:
    """
    When str(col["type"]) raises, the function falls back to __class__.__name__.
    This handles the documented sqla.types.JSON bug.
    """

    class BrokenType:
        def __str__(self) -> str:
            raise Exception("str() broken")

    col: dict[str, Any] = {"type": BrokenType()}

    result = get_col_type(col)

    assert result == "BrokenType"


def test_get_col_type_various_types() -> None:
    col_int = {"type": MagicMock(__str__=lambda self: "INTEGER")}
    col_text = {"type": MagicMock(__str__=lambda self: "TEXT")}

    assert get_col_type(col_int) == "INTEGER"
    assert get_col_type(col_text) == "TEXT"


def test_get_table_metadata_full_assembly() -> None:
    database = MagicMock()
    table = Table(table="users", schema="public")

    database.get_columns.return_value = [
        {"column_name": "id", "type": MagicMock(__str__=lambda self: "INTEGER")},
        {
            "column_name": "email",
            "type": MagicMock(__str__=lambda self: "VARCHAR(255)"),
            "comment": "user email",
        },
    ]
    database.get_pk_constraint.return_value = {
        "constrained_columns": ["id"],
        "name": "pk_users",
    }
    database.get_foreign_keys.return_value = []
    database.get_indexes.return_value = [
        {"name": "idx_email", "column_names": ["email"], "unique": True}
    ]
    database.get_table_comment.return_value = "Users table"
    database.select_star.return_value = "SELECT * FROM users"

    result = get_table_metadata(database, table)

    assert result["name"] == "users"
    assert result["comment"] == "Users table"
    assert result["selectStar"] == "SELECT * FROM users"
    assert result["primaryKey"]["column_names"] == ["id"]
    assert result["primaryKey"]["type"] == "pk"
    assert result["foreignKeys"] == []

    columns = result["columns"]
    assert len(columns) == 2

    id_col = columns[0]
    assert id_col["name"] == "id"
    assert id_col["type"] == "INTEGER"
    assert id_col["longType"] == "INTEGER"
    assert any(k["type"] == "pk" for k in id_col["keys"])  # type: ignore[index]

    email_col = columns[1]
    assert email_col["name"] == "email"
    assert email_col["type"] == "VARCHAR"
    assert email_col["longType"] == "VARCHAR(255)"
    assert email_col["comment"] == "user email"
    assert any(k["type"] == "index" for k in email_col["keys"])  # type: ignore[index]


def test_get_table_metadata_pk_none() -> None:
    database = MagicMock()
    table = Table(table="logs", schema="public")

    database.get_columns.return_value = [
        {"column_name": "message", "type": MagicMock(__str__=lambda self: "TEXT")},
    ]
    database.get_pk_constraint.return_value = None
    database.get_foreign_keys.return_value = []
    database.get_indexes.return_value = []
    database.get_table_comment.return_value = None
    database.select_star.return_value = "SELECT * FROM logs"

    result = get_table_metadata(database, table)

    assert result["primaryKey"] is None
    assert result["columns"][0]["keys"] == []


def test_get_table_metadata_pk_empty_constrained_columns() -> None:
    database = MagicMock()
    table = Table(table="logs", schema="public")

    database.get_columns.return_value = [
        {"column_name": "id", "type": MagicMock(__str__=lambda self: "INTEGER")},
    ]
    database.get_pk_constraint.return_value = {
        "constrained_columns": [],
        "name": None,
    }
    database.get_foreign_keys.return_value = []
    database.get_indexes.return_value = []
    database.get_table_comment.return_value = None
    database.select_star.return_value = "SELECT * FROM logs"

    result = get_table_metadata(database, table)

    # PK with empty constrained_columns is not treated as a key
    assert "column_names" not in result["primaryKey"]
    assert result["columns"][0]["keys"] == []


def test_get_table_metadata_no_columns() -> None:
    database = MagicMock()
    table = Table(table="empty_table", schema="public")

    database.get_columns.return_value = []
    database.get_pk_constraint.return_value = None
    database.get_foreign_keys.return_value = []
    database.get_indexes.return_value = []
    database.get_table_comment.return_value = None
    database.select_star.return_value = "SELECT * FROM empty_table"

    result = get_table_metadata(database, table)

    assert result["columns"] == []
    assert result["name"] == "empty_table"
    database.select_star.assert_called_once_with(
        table,
        show_cols=False,
        indent=True,
        cols=[],
        latest_partition=True,
    )


def test_get_table_metadata_column_type_truncation() -> None:
    database = MagicMock()
    table = Table(table="data", schema="public")

    database.get_columns.return_value = [
        {
            "column_name": "status",
            "type": MagicMock(__str__=lambda self: "ENUM('active','inactive')"),
        },
    ]
    database.get_pk_constraint.return_value = None
    database.get_foreign_keys.return_value = []
    database.get_indexes.return_value = []
    database.get_table_comment.return_value = None
    database.select_star.return_value = "SELECT * FROM data"

    result = get_table_metadata(database, table)

    col = result["columns"][0]
    assert col["type"] == "ENUM"
    assert col["longType"] == "ENUM('active','inactive')"
