from fastapi.testclient import TestClient

from faultlab import desk
from faultlab.bank import empty_database


def test_desk_acts_once_and_refuses_a_reused_key():
    body = {"key": "1/reconsider/a", "application_id": "a", "action": "reconsider"}
    with empty_database("recourse_desk") as conn, TestClient(desk.app) as client:
        conn.execute(desk.SCHEMA)
        assert [client.post("/remedies", json=body).json() for _ in range(2)] == [{"repeat": False}, {"repeat": True}]
        assert client.post("/remedies", json=body | {"application_id": "b"}).status_code == 409
        assert conn.execute("SELECT application_id FROM effect").fetchall() == [("a",)]
