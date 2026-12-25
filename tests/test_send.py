import httpx
import pytest

from conftest import OPERATOR, WORKER
from recourse.case import approve, list_sha256, open_case
from recourse.worker import work
from test_case import decide, ended
from test_worker import LOOSER


class Business:
    """Acts on each key once, like the real one must."""

    def __init__(self):
        self.requests, self.effects, self.fail = [], set(), None

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.receive), base_url="http://business")

    def receive(self, request):
        key = httpx.Response(200, content=request.content).json()["key"]
        self.requests.append(key)
        self.effects.add(key)
        if self.fail and len(self.requests) == 3:
            raise self.fail
        return httpx.Response(200)


@pytest.fixture
def approved(client, conn):
    decide(client, 100)
    case_id = open_case(conn, OPERATOR, ended(LOOSER), "asha")
    while work(conn, WORKER, None, "w"):
        pass
    for name in ("ravi", "meera"):
        approve(conn, case_id, name, list_sha256(conn, case_id))
    return [key for (key,) in conn.execute("SELECT key FROM remedy ORDER BY seq")]


def drain(conn, business):
    conn.execute("UPDATE job SET claim_until = now() - interval '1 second' WHERE done_at IS NULL")
    while work(conn, WORKER, business.client(), "w"):
        pass


def test_each_remedy_is_sent_once(conn, approved):
    business = Business()
    drain(conn, business)
    assert business.requests == approved
    drain(conn, business)
    assert business.requests == approved


def test_crash_after_the_business_acted(conn, approved):
    business = Business()
    business.fail = KeyboardInterrupt()  # the worker dies before it can save that the third was sent
    with pytest.raises(KeyboardInterrupt):
        drain(conn, business)
    drain(conn, business)
    assert business.requests == approved[:3] + approved[2:]
    assert business.effects == set(approved)
    assert conn.execute("SELECT count(*) FROM remedy WHERE sent_at IS NULL").fetchone() == (0,)


def test_business_being_down_is_tried_again(conn, approved):
    business = Business()
    business.fail = httpx.ConnectError("down")
    drain(conn, business)
    assert conn.execute("SELECT count(*) FROM job WHERE done_at IS NULL").fetchone() == (1,)
    drain(conn, business)
    assert business.effects == set(approved)


def test_nothing_is_sent_if_the_approved_list_changed(conn, approved):
    conn.execute("UPDATE remedy SET action = 'specialist' WHERE key = %s", (approved[0],))
    business = Business()
    drain(conn, business)
    assert business.requests == []
