"""Tests for SQL validation and identifier validation."""

import re

from app.services.database.manager import DatabaseManager
from app.services.database.validation import (
    validate_select,
    validate_general,
    validate_update,
    SQLValidationError,
)


def test_valid_identifier():
    valid = DatabaseManager._valid_identifier
    assert valid("college_db")
    assert valid("_db")
    assert valid("db123")
    assert not valid("123db")
    assert not valid("db-name")
    assert not valid("db name")
    assert not valid("")
    assert not valid("a" * 65)


def test_select_valid():
    result = validate_select("SELECT id, name FROM students WHERE marks > 80", active_database="college_db")
    assert result.valid is True
    assert result.statement_type == "SELECT"


def test_select_rejects_multi_statement():
    try:
        validate_select("SELECT 1; SELECT 2;", active_database="college_db")
    except SQLValidationError:
        return
    raise AssertionError("multi-statement SQL should be rejected")


def test_select_rejects_non_select():
    for bad in ["INSERT INTO students VALUES (1)", "DROP TABLE students", "UPDATE students SET x=1"]:
        try:
            validate_select(bad, active_database="college_db")
        except SQLValidationError:
            continue
        raise AssertionError(f"{bad!r} should be rejected for data queries")


def test_select_rejects_cross_database():
    try:
        validate_select("SELECT * FROM other_db.students", active_database="college_db")
    except SQLValidationError:
        return
    raise AssertionError("cross-database reference should be rejected")


def test_validate_general_returns_statement_type():
    result = validate_general("DROP DATABASE college_db")
    assert result.valid is True
    assert result.statement_type == "DROP"


def test_validate_update_accepts_one_table_and_where():
    result = validate_update(
        "UPDATE students SET phone = '555-0100' WHERE student_id = 7",
        active_database="college_db",
    )
    assert result.valid is True
    assert result.statement_type == "UPDATE"
    assert result.tables == ["students"]


def test_validate_update_rejects_missing_where_or_unsafe_target():
    unsafe_sql = [
        "UPDATE students SET phone = '555-0100'",
        "UPDATE students s SET phone = '555-0100' WHERE s.id = 7",
        "UPDATE students SET phone = '555-0100' WHERE id = 7; DELETE FROM students",
        "UPDATE other_db.students SET phone = '555-0100' WHERE id = 7",
        "UPDATE students SET phone = '555-0100' WHERE id = 7 -- comment",
    ]
    for sql in unsafe_sql:
        try:
            validate_update(sql, active_database="college_db")
        except SQLValidationError:
            continue
        raise AssertionError(f"{sql!r} should be rejected")
