import pytest
from streamlit.testing.v1 import AppTest
import streamlit_app as s

@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "DB", str(tmp_path / "test.db"))
    s.seed()
    with s.connect() as con:
        con.execute("UPDATE products SET stock_qty=10, unit_price=100, expiry_date=NULL WHERE product_id=1")

def stock():
    return int(s.query("SELECT stock_qty FROM products WHERE product_id=1").stock_qty[0])

def test_login():
    assert s.authenticate("admin", "admin123")["role"] == "admin"
    assert s.authenticate("admin", "bad") is None

def test_bill_total_and_stock():
    sid = s.create_sale(1, {1: 2}, 10)
    assert s.query("SELECT total_amount t FROM sales WHERE sale_id=?", (sid,)).t[0] == 180
    assert stock() == 8

@pytest.mark.parametrize("cart,discount", [({1: 11}, 0), ({1: -1}, 0), ({1: 1}, 101), ({}, 0), ({1: 1, 9999: 1}, 0)])
def test_bad_bill(cart, discount):
    with pytest.raises(ValueError):
        s.create_sale(1, cart, discount)
    assert stock() == 10

@pytest.mark.parametrize("field,value", [("unit_price", "nan"), ("stock_qty", "-1"), ("expiry_date", "2026-02-30")])
def test_bad_product(field, value):
    good = dict(name="New", category="X", unit_price="5", stock_qty="1", reorder_level="1", expiry_date="")
    with pytest.raises(ValueError):
        s.save_product({**good, field: value})

def test_pages_run():
    at = AppTest.from_string(f"import streamlit_app as s\ns.DB={s.DB!r}\ns.main()", default_timeout=60)
    at.run()
    for page in ("Dashboard", "Billing", "Products", "Reports"):
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, page
