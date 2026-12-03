from guji_manager.swap import site_pending_url


def test_dianben_two_digits():
    assert site_pending_url("96mid1ogzk", 5).endswith("book=96mid1ogzk&vol=05")
    assert site_pending_url("96mid1ogzk", 99).endswith("vol=99")


def test_dianben_vol_100_boundary():
    assert site_pending_url("96mid1ogzk", 100).endswith("vol=100")


def test_other_books_three_digits():
    assert site_pending_url("995ejelvk0", 40).endswith("book=995ejelvk0&vol=040")
    assert site_pending_url("995ejelvk0", 1).endswith("vol=001")
