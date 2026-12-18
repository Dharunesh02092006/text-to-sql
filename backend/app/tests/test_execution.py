from app.services.database.execution import MySQLExecutionService


def test_mysql_engine_url_preserves_special_characters_in_password():
    service = MySQLExecutionService()
    password = "p@ss/word"

    engine = service.get_engine(
        connection_id="test-connection",
        host="127.0.0.1",
        port=3306,
        username="root",
        password=password,
    )

    assert engine.url.password == password
    assert engine.url.host == "127.0.0.1"
    assert engine.url.database is None
    assert engine.url.query["charset"] == "utf8mb4"

    service.dispose_engine("test-connection")
