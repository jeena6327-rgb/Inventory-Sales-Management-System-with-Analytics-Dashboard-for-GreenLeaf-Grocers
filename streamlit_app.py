import hashlib, hmac, os, random, sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import pandas as pd
import plotly.express as px
import streamlit as st

DB = "greenleaf_st.db"
FIELDS = ["name", "category", "unit_price", "stock_qty", "reorder_level", "expiry_date"]
SCHEMA = """
CREATE TABLE users(user_id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN('admin','cashier')));
CREATE TABLE suppliers(supplier_id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT, email TEXT);
CREATE TABLE products(product_id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, category TEXT NOT NULL,
 unit_price REAL NOT NULL CHECK(unit_price>0), stock_qty INTEGER NOT NULL CHECK(stock_qty>=0),
 reorder_level INTEGER NOT NULL CHECK(reorder_level>=0), expiry_date TEXT,
 supplier_id INTEGER REFERENCES suppliers, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE sales(sale_id INTEGER PRIMARY KEY, sale_date TEXT NOT NULL, sale_time TEXT NOT NULL,
 user_id INTEGER NOT NULL REFERENCES users, total_amount REAL NOT NULL);
CREATE TABLE sale_items(sale_item_id INTEGER PRIMARY KEY, sale_id INTEGER NOT NULL REFERENCES sales,
 product_id INTEGER NOT NULL REFERENCES products, quantity INTEGER NOT NULL CHECK(quantity>0), price REAL NOT NULL);
"""

def now():
    return datetime.now(ZoneInfo("Asia/Kolkata"))

def today():
    return now().date()

@contextmanager
def connect():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:  # commit, or roll back on error
            yield con
    finally:
        con.close()

def query(sql, args=()):
    with connect() as con:
        return pd.read_sql_query(sql, con, params=args)

def hash_password(password, salt=None):
    salt = salt or os.urandom(16)
    return salt.hex() + ":" + hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000).hex()

def authenticate(username, password):
    with connect() as con:
        u = con.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if u and hmac.compare_digest(u["password_hash"], hash_password(password, bytes.fromhex(u["password_hash"].split(":")[0]))):
        return dict(u)

def save_product(data, product_id=None):
    name, category = str(data.get("name") or "").strip(), str(data.get("category") or "").strip()
    if not name or not category:
        raise ValueError("Name and category are required.")
    try:
        price = float(data["unit_price"])
        stock, reorder = int(str(data["stock_qty"])), int(str(data["reorder_level"]))
        expiry = str(data.get("expiry_date") or "").strip()
        expiry = date.fromisoformat(expiry).isoformat() if expiry else None
    except (ValueError, KeyError, TypeError):
        raise ValueError("Check price, stock, reorder level and expiry date (YYYY-MM-DD).")
    if not (0 < price <= 1_000_000 and stock >= 0 and reorder >= 0):
        raise ValueError("Price must be above 0; stock and reorder level cannot be negative.")
    values = [name, category, price, stock, reorder, expiry]
    try:
        with connect() as con:
            if product_id:
                con.execute(f"UPDATE products SET {'=?,'.join(FIELDS)}=? WHERE product_id=?", values + [product_id])
            else:
                con.execute(f"INSERT INTO products({','.join(FIELDS)}) VALUES(?,?,?,?,?,?)", values)
    except sqlite3.IntegrityError:
        raise ValueError(f"A product named '{name}' already exists (it may be deleted).")

def create_sale(user_id, cart, discount=0):
    if not cart:
        raise ValueError("Add at least one item.")
    if not 0 <= discount <= 100:
        raise ValueError("Discount must be 0 to 100%.")
    t, total = now(), 0
    with connect() as con:
        sid = con.execute("INSERT INTO sales(sale_date,sale_time,user_id,total_amount) VALUES(?,?,?,0)",
                          (t.date().isoformat(), t.strftime("%H:%M:%S"), user_id)).lastrowid
        for pid, qty in cart.items():
            p = con.execute("SELECT * FROM products WHERE product_id=? AND active=1", (pid,)).fetchone()
            if not p or not isinstance(qty, int) or qty <= 0:
                raise ValueError("Invalid product or quantity.")
            if p["expiry_date"] and p["expiry_date"] < t.date().isoformat():
                raise ValueError(f"{p['name']} has expired.")
            if not con.execute("UPDATE products SET stock_qty=stock_qty-? WHERE product_id=? AND stock_qty>=?",
                               (qty, pid, qty)).rowcount:
                raise ValueError(f"Only {p['stock_qty']} of {p['name']} in stock.")
            price = round(p["unit_price"] * (1 - discount / 100), 2)
            con.execute("INSERT INTO sale_items(sale_id,product_id,quantity,price) VALUES(?,?,?,?)", (sid, pid, qty, price))
            total += price * qty
        con.execute("UPDATE sales SET total_amount=? WHERE sale_id=?", (round(total, 2), sid))
    return sid

def seed():
    random.seed(42)
    with connect() as con:
        con.executescript(SCHEMA)
        for name, role in (("admin", "admin"), ("cashier", "cashier")):
            con.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)", (name, hash_password(name + "123"), role))
        con.execute("INSERT INTO suppliers(name,phone,email) VALUES('Demo Supplier','9000000000','demo@example.com')")
        catalog = {"Staples": "Rice,Flour,Toor Dal,Urad Dal,Sugar,Salt,Rava,Poha,Ragi,Oil",
                   "Dairy": "Milk,Curd,Paneer,Butter,Cheese,Ghee,Buttermilk,Lassi,Cream,Khoa",
                   "Fruits": "Banana,Apple,Orange,Mango,Grapes,Papaya,Guava,Pomegranate,Pineapple,Sapota",
                   "Vegetables": "Tomato,Onion,Potato,Carrot,Beans,Brinjal,Cabbage,Spinach,Okra,Beetroot",
                   "Snacks": "Biscuits,Murukku,Chips,Mixture,Noodles,Chocolate,Rusk,Popcorn,Cake,Peanuts",
                   "Household": "Detergent,Soap,Cleaner,Toothpaste,Shampoo,Matchbox,Bags,Broom,Brush,Mop"}
        for cat, names in catalog.items():
            for name in names.split(","):
                stock = random.randint(1, 8) if random.random() < .15 else random.randint(20, 150)
                expiry = today() + timedelta(random.randint(3, 30 if cat in ("Dairy", "Fruits", "Vegetables") else 400))
                con.execute("INSERT INTO products(name,category,unit_price,stock_qty,reorder_level,expiry_date,supplier_id) "
                            "VALUES(?,?,?,?,10,?,1)", (name, cat, random.randint(15, 350), stock, expiry.isoformat()))
        items = con.execute("SELECT product_id,unit_price FROM products").fetchall()[:-5]
        for _ in range(800):
            basket = [(p, random.randint(1, 4)) for p in random.sample(items, random.randint(1, 5))]
            sid = con.execute("INSERT INTO sales(sale_date,sale_time,user_id,total_amount) VALUES(?,?,?,?)",
                              ((today() - timedelta(random.randint(1, 179))).isoformat(), f"{random.randint(8, 20):02}:00:00",
                               random.randint(1, 2), sum(p["unit_price"] * q for p, q in basket))).lastrowid
            con.executemany("INSERT INTO sale_items(sale_id,product_id,quantity,price) VALUES(?,?,?,?)",
                            [(sid, p["product_id"], q, p["unit_price"]) for p, q in basket])

def products():
    return query("SELECT product_id," + ",".join(FIELDS) + " FROM products WHERE active=1 ORDER BY name")

def alerts(df):
    soon = (today() + timedelta(15)).isoformat()
    return df[df.stock_qty <= df.reorder_level], df[(df.stock_qty > 0) & df.expiry_date.notna() & (df.expiry_date.fillna("") <= soon)]

def download(label, df, filename):
    safe = df.map(lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v)
    st.download_button(label, safe.to_csv(index=False), filename, "text/csv", key=filename)

def show(df):
    st.dataframe(df, hide_index=True)

def dashboard(user):
    low, exp = alerts(products())
    st.subheader(f"Low stock ({len(low)})")
    show(low[["name", "stock_qty", "reorder_level"]])
    st.subheader(f"Expiring in 15 days ({len(exp)})")
    show(exp[["name", "expiry_date", "stock_qty"]])

def product_page(user):
    df = products()
    a, b, c, d = st.columns(4)
    search = a.text_input("Search name")
    cats = b.multiselect("Category", sorted(df.category.unique()))
    stock = c.selectbox("Stock", ["Any", "In good stock", "Low", "Out"])
    expiry = d.selectbox("Expiry", ["Any", "Expired", "Within 15 days"])
    top = int(df.unit_price.max() if len(df) else 1) + 1
    lo, hi = st.slider("Price (₹)", 0, top, (0, top))
    view = df[df.name.str.contains(search, case=False, regex=False) & df.unit_price.between(lo, hi)]
    if cats:
        view = view[view.category.isin(cats)]
    if stock != "Any":
        q, r = view.stock_qty, view.reorder_level
        view = view[{"In good stock": q > r, "Low": q <= r, "Out": q == 0}[stock]]
    if expiry != "Any":
        dates, t = view.expiry_date.fillna("9999"), today().isoformat()
        view = view[dates < t if expiry == "Expired" else dates.between(t, (today() + timedelta(15)).isoformat())]
    e, f = st.columns(2)
    key = e.selectbox("Sort by", ["name", "unit_price", "stock_qty", "expiry_date"])
    view = view.sort_values(key, ascending=not f.checkbox("High to low"), na_position="last")
    show(view)
    download("Export CSV", view, "products.csv")

    names = dict(zip(df.product_id, df.name))
    pid = st.selectbox("Add or edit", [0, *names], format_func=lambda i: names.get(i, "New product"))
    old = df[df.product_id == pid].iloc[0].to_dict() if pid else {}
    with st.form(f"product_{pid}"):
        data = {f: st.text_input(f.replace("_", " ").capitalize(), "" if pd.isna(old.get(f, "")) else str(old.get(f, "")))
                for f in FIELDS}
        if st.form_submit_button("Save product"):
            try:
                save_product(data, int(pid) or None)
                st.success("Saved.")
            except ValueError as e:
                st.error(str(e))
    if pid and st.checkbox("Confirm delete", key=f"confirm_{pid}") and st.button("Delete product"):
        with connect() as con:
            con.execute("UPDATE products SET active=0 WHERE product_id=?", (int(pid),))
        st.rerun()

    file = st.file_uploader("Import products (CSV)", type="csv")
    if file and st.button("Import"):
        try:
            rows = pd.read_csv(file, dtype=str, keep_default_na=False, encoding="utf-8-sig")
            added = 0
            for line, row in enumerate(rows.to_dict("records"), 2):
                try:
                    save_product(row)
                    added += 1
                except ValueError as e:
                    st.warning(f"Row {line}: {e}")
            st.success(f"Imported {added} products.")
        except (ValueError, pd.errors.ParserError):
            st.error("That file could not be read as CSV.")

def billing(user):
    df = products()
    df = df[df.stock_qty > 0]
    a, b, c = st.columns(3)
    search = a.text_input("Find product")
    cat = b.selectbox("Category", ["All", *sorted(df.category.unique())])
    top = c.number_input("Max price ₹", 0, 1_000_000, 1_000_000)
    view = df[df.name.str.contains(search, case=False, regex=False) & ((df.category == cat) | (cat == "All")) & (df.unit_price <= top)]
    labels = {int(r.product_id): f"{r['name']} - ₹{r.unit_price:g} ({r.stock_qty} left)" for _, r in view.iterrows()}
    cart = st.session_state.setdefault("cart", {})
    pid = st.selectbox("Product", list(labels), format_func=labels.get)
    qty = st.number_input("Quantity", 1, 1000, 1)
    if st.button("Add to bill") and pid:
        cart[pid] = cart.get(pid, 0) + int(qty)
    if cart:
        all_p = products().set_index("product_id")
        lines = pd.DataFrame([{"item": all_p.name.get(i, "Deleted"), "quantity": q, "price": all_p.unit_price.get(i, 0)}
                              for i, q in cart.items()])
        lines["amount"] = lines.quantity * lines.price
        show(lines)
        discount = st.number_input("Discount %", 0.0, 100.0, 0.0)
        st.metric("To pay", f"₹{lines.amount.sum() * (1 - discount / 100):,.2f}")
        a, b = st.columns(2)
        if b.button("Clear bill"):
            cart.clear()
            st.rerun()
        if a.button("Create bill", type="primary"):
            try:
                st.session_state.last = create_sale(user["user_id"], cart, discount)
                cart.clear()
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    if sid := st.session_state.get("last"):
        bill = query("SELECT p.name item,i.quantity,i.price,i.quantity*i.price amount FROM sale_items i "
                     "JOIN products p USING(product_id) WHERE sale_id=?", (sid,))
        st.success(f"Bill #{sid} saved. Total ₹{bill.amount.sum():,.2f}")
        show(bill)
        download("Download bill CSV", bill, f"bill_{sid}.csv")

def reports(user):
    a, b, c = st.columns(3)
    period = a.selectbox("Period", ["Last 180 days", "Today", "Last 7 days", "Last 30 days", "Custom"])
    cat = b.selectbox("Category", ["All", *sorted(products().category.unique())])
    staff = c.selectbox("Staff", ["All", *query("SELECT username FROM users").username])
    d, e, f, g = st.columns(4)
    find, minbill = d.text_input("Product contains"), e.number_input("Min bill ₹", 0, 1_000_000, 0)
    week = f.multiselect("Weekday", ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    topn = g.slider("Top products", 3, 20, 10)
    days = {"Today": 1, "Last 7 days": 7, "Last 30 days": 30}.get(period, 180)
    start, end = today() - timedelta(days - 1), today()
    if period == "Custom":
        start, end = st.date_input("From", start), st.date_input("To", end)
        if start > end:
            st.error("Start date must be on or before end date.")
            return
    base = query("SELECT s.sale_id,s.sale_date date,u.username,p.name,p.category,i.quantity,i.quantity*i.price revenue "
                 "FROM sales s JOIN users u USING(user_id) JOIN sale_items i USING(sale_id) JOIN products p USING(product_id)")
    stock = products()
    if cat != "All":
        base, stock = base[base.category == cat], stock[stock.category == cat]
    df = base[base.date.between(start.isoformat(), end.isoformat())]
    if staff != "All":
        df = df[df.username == staff]
    df = df[df.name.str.contains(find, case=False, regex=False)]
    df = df[df.groupby("sale_id").revenue.transform("sum") >= minbill]
    if week:
        df = df[pd.to_datetime(df.date).dt.strftime("%a").isin(week)]
    revenue, bills, units = df.revenue.sum(), df.sale_id.nunique(), stock.stock_qty.sum()
    low, exp = alerts(stock)
    share = df.groupby("category").revenue.sum().max() / revenue * 100 if revenue else 0
    kpis = {"Revenue": f"₹{revenue:,.0f}", "Average bill": f"₹{revenue / bills if bills else 0:,.0f}",
            "Stock turnover": f"{df.quantity.sum() / units if units else 0:.2f}", "Low stock": len(low),
            "Top category share": f"{share:.1f}%"}
    for col, (k, v) in zip(st.columns(5), kpis.items()):
        col.metric(k, v)
    metric = st.radio("Charts show", ["revenue", "quantity"], horizontal=True)
    if df.empty:
        st.info("No sales for these filters.")
    else:
        for title, key in (("Daily sales", "date"), ("Monthly sales", "month"), (f"Top {topn} products", "name"), ("Category share", "category")):
            data = df.assign(month=df.date.str[:7]).groupby(key)[["revenue", "quantity"]].sum().reset_index()
            if key == "name":
                data = data.nlargest(topn, metric)
            fig = px.pie(data, names=key, values=metric, title=title) if key == "category" else \
                px.bar(data, x=key, y=metric, title=title)
            st.plotly_chart(fig)
            download(f"Export {title.lower()}", data, f"{key}.csv")
    recent = base[base.date >= (today() - timedelta(30)).isoformat()].groupby("name").quantity.sum()
    slow = stock.assign(sold_30_days=stock.name.map(recent).fillna(0).astype(int)).query("sold_30_days <= 3")
    for title, table in (("Slow-moving products", slow[["name", "stock_qty", "sold_30_days"]]),
                         ("Low stock report", low), ("Expiry report", exp)):
        st.subheader(title)
        show(table)
        download(f"Export {title.lower()}", table, title.split()[0].lower() + ".csv")

def main():
    st.set_page_config(page_title="GreenLeaf Grocers", layout="wide")
    if not os.path.exists(DB):
        seed()
    with connect() as con:
        user = dict(con.execute("SELECT * FROM users WHERE username=?", (st.sidebar.selectbox("View as", ["admin", "cashier"]),)).fetchone())
    pages = {"Dashboard": dashboard, "Billing": billing}
    if user["role"] == "admin":
        pages |= {"Products": product_page, "Reports": reports}
    choice = st.sidebar.radio("Menu", list(pages))
    st.title(choice)
    pages[choice](user)

if __name__ == "__main__":
    main()
