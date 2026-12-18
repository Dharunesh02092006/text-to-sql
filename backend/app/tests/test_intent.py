"""Tests for intent routing."""

from app.services.chat.intent import (
    route,
    INTENT_CREATE_DATABASE,
    INTENT_DROP_DATABASE,
    INTENT_LIST_DATABASES,
    INTENT_TEST_DATABASE,
    INTENT_SWITCH_DATABASE,
    INTENT_DATA_QUERY,
    INTENT_CREATE_TABLE,
    INTENT_REGISTER_DATABASE,
    INTENT_COUNT_TABLES,
    INTENT_UPDATE_RECORD,
)


def test_create_database():
    result = route("Create a database called college_db")
    assert result.intent == INTENT_CREATE_DATABASE
    assert result.entities.get("database") == "college_db"


def test_drop_database():
    result = route("Delete the test database")
    assert result.intent == INTENT_DROP_DATABASE


def test_list_databases():
    result = route("List my databases")
    assert result.intent == INTENT_LIST_DATABASES


def test_test_database():
    result = route("Test the connection")
    assert result.intent == INTENT_TEST_DATABASE


def test_switch_database():
    result = route("Switch to college_db")
    assert result.intent == INTENT_SWITCH_DATABASE
    assert result.entities.get("database") == "college_db"


def test_register_database():
    result = route("Register a database")
    assert result.intent == INTENT_REGISTER_DATABASE


def test_create_table():
    result = route("Create a students table with student_id, name, and marks")
    assert result.intent == INTENT_CREATE_TABLE
    assert result.entities.get("table") == "students"


def test_data_query_default():
    result = route("How many students scored above 80?")
    assert result.intent == INTENT_DATA_QUERY


def test_count_tables():
    result = route("How many tables this database contains?")
    assert result.intent == INTENT_COUNT_TABLES


def test_update_record_and_common_typo():
    assert route("Update the student's phone number").intent == INTENT_UPDATE_RECORD
    assert route("Upadate the student's phone number").intent == INTENT_UPDATE_RECORD
