from temperature import c_to_f, f_to_c


def test_freezing():
    assert c_to_f(0) == 32


def test_boiling():
    assert c_to_f(100) == 212


def test_inverse():
    assert f_to_c(32) == 0


def test_negative():
    assert f_to_c(-40) == -40
