from datetime import date

from ettle.fold import Obj
from ettle.where import describe, failures

CTX = {"as_of": date(2027, 3, 1)}


def o(**f):
    return Obj(kind="calibration", id="C1", fields=f)


def test_equality_lists_and_membership():
    assert failures(o(type="imu"), {"type": "imu"}, CTX) == []
    assert failures(o(type="cam"), {"type": "imu"}, CTX) == ["type is cam, needs imu"]
    assert failures(o(sev="high"), {"sev": ["high", "critical"]}, CTX) == []
    assert failures(o(v=["sim", "bench"]), {"v": {"contains": "sim"}}, CTX) == []
    assert failures(o(v=["bench"]), {"v": "sim"}, CTX)


def test_dates_and_as_of_offsets():
    assert failures(o(valid_until="2027-03-01"), {"valid_until": {"gte": "$as_of"}}, CTX) == []
    assert failures(o(valid_until="2027-02-01"), {"valid_until": {"gte": "$as_of-27d"}}, CTX)
    assert failures(o(valid_until="2027-02-01"), {"valid_until": {"gte": "$as_of-28d"}}, CTX) == []
    msg = failures(o(valid_until="2027-02-14"), {"valid_until": {"gte": "$as_of"}}, CTX)[0]
    assert msg == "valid_until is 2027-02-14, needs on or after 2027-03-01"


def test_presence_and_nested_fields():
    assert failures(o(evidence=[]), {"evidence": {"nonempty": True}}, CTX) == ["evidence is empty"]
    assert failures(o(firmware={"main": "1.5.0"}), {"firmware.main": {"exists": True}}, CTX) == []
    assert failures(o(), {"firmware.main": {"exists": True}}, CTX) == ["firmware.main is missing"]
    assert failures(o(), {"result": "pass"}, CTX) == ["result is missing (needs eq pass)"]


def test_numbers_and_describe():
    assert failures(o(n=3), {"n": {"gte": 2}}, CTX) == []
    assert failures(o(n=1), {"n": {"gte": 2}}, CTX) == ["n is 1, needs at least 2"]
    assert describe({"valid_until": {"gte": "$as_of"}, "evidence": {"nonempty": True}}, CTX) == \
        "valid_until >= 2027-03-01, evidence present"
