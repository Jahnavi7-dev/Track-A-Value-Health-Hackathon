"""fake_db.new_ids stays inside the contract's ID space (claim.schema.json) and never issues mock IDs."""

import pytest

from src.engine import fake_db


def conn_with(claim_ids=(), next_claim=1, bill_ids=(), next_bill=1):
    conn = fake_db.get_connection()
    conn.next_claim_no, conn.next_bill_no = next_claim, next_bill
    for cid in claim_ids:
        conn.claims.append({"claim_id": cid, "bills": []})
    if bill_ids:
        conn.claims.append({"claim_id": "CLM-0000", "bills": [{"bill_id": b} for b in bill_ids]})
    return conn


def test_first_ids():
    assert fake_db.new_ids(fake_db.get_connection(), 2) == ("CLM-0001", ["BILL-00001", "BILL-00002"])


def test_stored_ids_are_skipped():
    conn = conn_with(claim_ids=["CLM-0001", "CLM-0002"], bill_ids=["BILL-00001"])
    assert fake_db.new_ids(conn, 1) == ("CLM-0003", ["BILL-00002"])


# --------------------------------------------------------------------------- upper edge: CLM-9000


def test_last_claim_id_is_clm_9000():
    conn = conn_with(next_claim=8999)
    assert [fake_db.new_ids(conn, 0)[0] for _ in range(2)] == ["CLM-8999", "CLM-9000"]


def test_after_clm_9000_raises_instead_of_clm_9001_or_10000():
    conn = conn_with(next_claim=9000)
    assert fake_db.new_ids(conn, 0)[0] == "CLM-9000"
    with pytest.raises(fake_db.IdSpaceExhausted, match=r"CLM-9000 is the last.*CLM-9001..CLM-9999 are reserved"):
        fake_db.new_ids(conn, 0)


def test_stored_clm_9000_does_not_push_into_the_reserved_range():
    """The self-review case: CLM-9000 already stored used to give CLM-9001."""
    conn = conn_with(claim_ids=["CLM-9000"], next_claim=9000)
    with pytest.raises(fake_db.IdSpaceExhausted):
        fake_db.new_ids(conn, 0)


@pytest.mark.parametrize("start", [1, 8990, 9000])
def test_never_returns_a_reserved_or_five_digit_claim_id(start):
    conn, issued = conn_with(next_claim=start), []
    while True:
        try:
            issued.append(fake_db.new_ids(conn, 0)[0])
        except fake_db.IdSpaceExhausted:
            break
    numbers = [int(c[4:]) for c in issued]
    assert max(numbers) == 9000 and all(len(c) == 8 for c in issued)
    assert not any(9001 <= n <= 9999 for n in numbers)


# --------------------------------------------------------------------------- upper edge: BILL-99999


def test_last_bill_id_is_bill_99999_then_raises():
    conn = conn_with(next_bill=99998)
    assert fake_db.new_ids(conn, 2)[1] == ["BILL-99998", "BILL-99999"]
    with pytest.raises(fake_db.IdSpaceExhausted, match="BILL-99999 is the last"):
        fake_db.new_ids(conn, 1)


def test_a_failed_call_consumes_nothing():
    conn = conn_with(next_claim=5, next_bill=99999)
    with pytest.raises(fake_db.IdSpaceExhausted):
        fake_db.new_ids(conn, 2)  # the 2nd bill doesn't fit
    assert (conn.next_claim_no, conn.next_bill_no) == (5, 99999)
    assert fake_db.new_ids(conn, 1) == ("CLM-0005", ["BILL-99999"])
