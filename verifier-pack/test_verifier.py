"""The test: every obligation settles and the answers are consistent."""
import sys

from verifier import Verifier


def test_all_obligations_settle():
    v = Verifier()
    res = v.all()
    assert len(res) == 6
    for r in res:
        assert r["kind"] in ("proved", "refuted", "measured", "blocked")
        assert r["evidence"]
        assert r["certificate"]
        assert r["id"]


def test_the_contraction_is_proved():
    v = Verifier()
    r = v.contraction()
    assert r["kind"] == "proved", r["evidence"]
    assert "witness" in r["evidence"]


def test_the_measure_is_a_rate():
    v = Verifier()
    m = v.measure()
    assert 0.0 <= m["density"] <= 1.0
    assert m["proved"] + m["refuted"] + m["measured"] + m["blocked"] == 6


def test_the_certificate_is_stable():
    # the same seed gives the same certificate, so a result is reproducible
    a = Verifier(seed=137).contraction()
    b = Verifier(seed=137).contraction()
    assert a["id"] == b["id"]


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS %s" % name)
            except Exception as e:
                fails += 1
                print("FAIL %s: %s" % (name, str(e)[:120]))
    print("the failures: %d" % fails)
    sys.exit(1 if fails else 0)
