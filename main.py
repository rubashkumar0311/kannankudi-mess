import os
import uvicorn
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import sqlite3
import hashlib
import hmac
import base64
import secrets

app = FastAPI(title="Kannankudi Mess Cloud Billing")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_FILE = "restaurant_billing.db"

def hash_password(password, salt=None, iterations=200000):
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256$%d$%s$%s" % (iterations, base64.urlsafe_b64encode(salt).rstrip(b"=").decode("ascii"), base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii"))

def verify_password(password, stored):
    try:
        algo, iterations, salt_b64, digest_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_b64 + "=" * (-len(salt_b64) % 4))
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
        stored_digest = base64.urlsafe_b64decode(digest_b64 + "=" * (-len(digest_b64) % 4))
        return hmac.compare_digest(digest, stored_digest)
    except Exception:
        return False

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS menu_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT,
            order_type TEXT,
            total_amount REAL,
            edit_reason TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER,
            item_name TEXT,
            quantity INTEGER,
            price REAL,
            FOREIGN KEY (order_id) REFERENCES orders (id)
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT DEFAULT 'admin'
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            role TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    
    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        default_pwd = hash_password("admin123")
        cursor.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)", ("admin", default_pwd, "admin"))
        conn.commit()

    cursor.execute("SELECT COUNT(*) FROM menu_items")
    if cursor.fetchone()[0] == 0:
        default_items = [
            ("Idli (2 pcs)", "Morning", 30.0),
            ("Vada (1 pc)", "Morning", 15.0),
            ("Poori (2 pcs with Masala)", "Morning", 50.0),
            ("Ven Pongal", "Morning", 60.0),
            ("Extra Sambar", "Morning", 10.0),
            ("Extra Chutney", "Morning", 10.0),
            ("Meals (Rice + Sambar + Kozhambu + Rasam + Poriyal)", "Afternoon", 90.0),
            ("Lunch Sambar Rice", "Afternoon", 60.0),
            ("Kaarakozhambu Rice", "Afternoon", 70.0),
            ("Extra Poriyal", "Afternoon", 20.0),
            ("Buttermilk / Moor", "Afternoon", 15.0),
            ("Parcel Packing Charge", "Other", 5.0)
        ]
        cursor.executemany("INSERT INTO menu_items (name, category, price) VALUES (?, ?, ?)", default_items)
        conn.commit()
    conn.close()

init_db()

class CartItem(BaseModel):
    name: str
    quantity: int
    price: float

class OrderCreate(BaseModel):
    customer_name: Optional[str] = "Walk-in"
    order_type: str
    items: List[CartItem]
    total_amount: float

class OrderUpdate(BaseModel):
    total_amount: float
    reason: Optional[str] = ""

class LoginRequest(BaseModel):
    username: str
    password: str

def verify_admin(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    token = authorization.split(" ")[1]
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sessions WHERE token = ?", (token,))
    sess = cursor.fetchone()
    conn.close()
    if not sess or sess["role"] != "admin":
        raise HTTPException(status_code=403, detail="Forbidden: Admin access only")
    return sess["username"]

@app.get("/", response_class=HTMLResponse)
def read_root():
    return """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Kannankudi Mess - 60 Years Village Legacy</title>
    <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-amber-50 text-gray-800 font-sans p-4">
    <div class="max-w-7xl mx-auto">
        <header class="bg-amber-900 text-amber-50 p-5 rounded-2xl shadow-xl flex flex-col md:flex-row justify-between items-center mb-6 border-b-4 border-amber-600">
            <div>
                <span class="bg-amber-700 text-amber-200 text-xs px-3 py-1 rounded-full font-bold uppercase tracking-wider">Est. 60 Years • Village Style Home Food</span>
                <h1 class="text-3xl font-extrabold mt-2 tracking-tight text-white">🌿 Kannankudi Mess (கண்ணங்குடி மெஸ்)</h1>
                <p class="text-amber-200 text-sm mt-1">Aammi Kal Aracha Sambar, Homemade Spices & Pure Village Traditional Taste</p>
            </div>
            <div class="space-x-2 mt-4 md:mt-0 flex gap-2">
                <button onclick="switchTab('billing')" id="btn-billing" class="px-5 py-2.5 rounded-xl font-bold bg-amber-600 text-white shadow">Billing Screen</button>
                <button onclick="switchTab('reports')" id="btn-reports" class="px-5 py-2.5 rounded-xl font-bold bg-amber-950 text-amber-200 shadow">Sales & Reports</button>
                <button onclick="openLogin()" class="px-4 py-2.5 rounded-xl font-bold bg-amber-800 text-amber-100 shadow">👤 Admin Login</button>
            </div>
        </header>

        <!-- BILLING TAB -->
        <div id="view-billing" class="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div class="lg:col-span-2 space-y-4">
                <div class="bg-white p-4 rounded-2xl shadow-sm border border-amber-200 flex justify-between items-center">
                    <h2 class="text-xl font-bold text-amber-900">Menu Items</h2>
                    <span class="text-xs font-bold text-amber-700 bg-amber-100 px-3 py-1 rounded-full">Tap to Add</span>
                </div>
                <div id="menu-container" class="grid grid-cols-1 sm:grid-cols-2 gap-3"></div>
            </div>

            <div class="bg-white p-5 rounded-2xl shadow-xl border border-amber-200 space-y-4 h-fit sticky top-4">
                <h2 class="text-xl font-bold text-amber-900 border-b pb-2">🛒 Current Bill</h2>
                <div id="cart-items" class="space-y-2 max-h-60 overflow-y-auto">
                    <p class="text-gray-400 text-sm italic text-center py-4">Cart is empty</p>
                </div>
                <div class="border-t pt-3 space-y-2">
                    <div class="flex justify-between text-lg font-bold text-amber-900">
                        <span>Total:</span>
                        <span id="cart-total">₹0</span>
                    </div>
                </div>
                <button onclick="checkout()" class="w-full py-3 rounded-xl font-bold text-white shadow-lg bg-emerald-600 hover:bg-emerald-700 transition">
                    🖨️ Complete Bill
                </button>
            </div>
        </div>

        <!-- REPORTS TAB -->
        <div id="view-reports" class="hidden bg-white p-6 rounded-2xl shadow-sm border border-amber-200 max-w-5xl mx-auto space-y-6">
            <div class="flex justify-between items-center border-b pb-3">
                <h2 class="text-2xl font-bold text-amber-900">📊 Recent Transactions</h2>
                <button onclick="loadReports()" class="px-3 py-1.5 bg-amber-100 text-amber-800 rounded-lg text-sm font-bold">🔄 Refresh</button>
            </div>
            <div class="overflow-x-auto rounded-xl border border-amber-200">
                <table class="w-full text-left border-collapse">
                    <thead>
                        <tr class="bg-amber-100 text-amber-900 text-sm">
                            <th class="p-3">Order ID</th>
                            <th class="p-3">Customer</th>
                            <th class="p-3">Type</th>
                            <th class="p-3">Total</th>
                            <th class="p-3">Reason / Edit</th>
                            <th class="p-3">Time</th>
                            <th class="p-3">Action</th>
                        </tr>
                    </thead>
                    <tbody id="report-table-body" class="text-sm"></tbody>
                </table>
            </div>
        </div>

        <!-- LOGIN MODAL -->
        <div id="login-modal" class="hidden fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
            <div class="bg-white rounded-2xl max-w-sm w-full p-6 shadow-2xl space-y-4">
                <h2 class="text-xl font-bold text-amber-900">Admin Login</h2>
                <input id="login-user" type="text" placeholder="Username (admin)" class="w-full px-3 py-2 border rounded-lg text-sm">
                <input id="login-pass" type="password" placeholder="Password (admin123)" class="w-full px-3 py-2 border rounded-lg text-sm">
                <div class="flex gap-2">
                    <button onclick="doLogin()" class="flex-1 py-2 bg-amber-700 text-white rounded-lg font-bold text-sm">Login</button>
                    <button onclick="closeLogin()" class="px-3 py-2 bg-gray-200 rounded-lg text-sm">Cancel</button>
                </div>
            </div>
        </div>
    </div>

    <script>
        let menuItems = [];
        let cart = [];
        let authToken = localStorage.getItem('km_token') || '';

        async function init() {
            try {
                const res = await fetch('/api/menu');
                menuItems = await res.json();
                renderMenu();
            } catch (e) {
                console.error(e);
            }
        }

        function renderMenu() {
            const container = document.getElementById('menu-container');
            container.innerHTML = menuItems.map(m => `
                <div onclick="addToCart('${m.name}', ${m.price})" class="bg-amber-50 hover:bg-amber-100 border border-amber-200 p-4 rounded-xl cursor-pointer transition shadow-sm">
                    <div class="font-bold text-amber-950">${m.name}</div>
                    <div class="text-amber-700 font-extrabold mt-1">₹${m.price}</div>
                </div>
            `).join('');
        }

        function addToCart(name, price) {
            const existing = cart.find(i => i.name === name);
            if (existing) {
                existing.quantity += 1;
            } else {
                cart.push({ name, quantity: 1, price });
            }
            renderCart();
        }

        function renderCart() {
            const container = document.getElementById('cart-items');
            if (cart.length === 0) {
                container.innerHTML = '<p class="text-gray-400 text-sm italic text-center py-4">Cart is empty</p>';
                document.getElementById('cart-total').textContent = '₹0';
                return;
            }
            let total = 0;
            container.innerHTML = cart.map((i, idx) => {
                total += i.price * i.quantity;
                return `<div class="flex justify-between items-center text-sm border-b pb-1">
                    <div><b>${i.name}</b> x ${i.quantity}</div>
                    <div class="flex items-center gap-2">
                        <span class="font-bold">₹${i.price * i.quantity}</span>
                        <button onclick="cart.splice(${idx},1); renderCart()" class="text-red-500 font-bold px-1">✕</button>
                    </div>
                </div>`;
            }).join('');
            document.getElementById('cart-total').textContent = '₹' + total;
        }

        async function checkout() {
            if (cart.length === 0) { alert('Cart empty'); return; }
            let total = cart.reduce((s, i) => s + i.price * i.quantity, 0);
            try {
                const res = await fetch('/api/orders', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ customer_name: 'Walk-in', order_type: 'Dining', items: cart, total_amount: total })
                });
                const data = await res.json();
                if (data.status === 'success') {
                    alert('Bill generated successfully! ID: #' + data.order_id);
                    cart = [];
                    renderCart();
                } else {
                    alert('Error generating bill');
                }
            } catch (e) {
                alert('Connection error');
            }
        }

        function switchTab(tab) {
            document.getElementById('view-billing').classList.toggle('hidden', tab !== 'billing');
            document.getElementById('view-reports').classList.toggle('hidden', tab !== 'reports');
            if (tab === 'reports') loadReports();
        }

        async function loadReports() {
            try {
                const res = await fetch('/api/reports/sales');
                const orders = await res.json();
                const tbody = document.getElementById('report-table-body');
                if (orders.length === 0) {
                    tbody.innerHTML = '<tr><td colspan="7" class="p-4 text-center text-gray-400">No orders yet.</td></tr>';
                    return;
                }
                tbody.innerHTML = orders.map(o => `
                    <tr class="border-b hover:bg-amber-50">
                        <td class="p-3">#${o.id}</td>
                        <td class="p-3">${o.customer_name}</td>
                        <td class="p-3">${o.order_type}</td>
                        <td class="p-3 font-bold">₹${o.total_amount}</td>
                        <td class="p-3 text-xs text-gray-600">${o.edit_reason || '—'}</td>
                        <td class="p-3 text-xs text-gray-500">${o.created_at}</td>
                        <td class="p-3"><button onclick="editOrder(${o.id}, ${o.total_amount})" class="px-2.5 py-1 bg-amber-700 text-white rounded-lg text-xs font-bold">✏️ Edit</button></td>
                    </tr>
                `).join('');
            } catch (e) {
                console.error(e);
            }
        }

        async function editOrder(id, currentTotal) {
            if (!authToken) { alert('Admin login thevai! Please login first.'); openLogin(); return; }
            const newAmt = prompt('Correct total amount (₹):', currentTotal);
            if (newAmt === null) return;
            const reason = prompt('Enna reason-ku amount change panringa?', 'Correction');
            if (!reason) return;
            try {
                const res = await fetch('/api/orders/' + id, {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + authToken },
                    body: JSON.stringify({ total_amount: parseFloat(newAmt), reason: reason })
                });
                const data = await res.json();
                if (data.status === 'success') {
                    alert('Updated successfully!');
                    loadReports();
                } else {
                    alert(data.message || 'Update failed');
                }
            } catch (e) {
                alert('Error updating order');
            }
        }

        function openLogin() { document.getElementById('login-modal').classList.remove('hidden'); }
        function closeLogin() { document.getElementById('login-modal').classList.add('hidden'); }

        async function doLogin() {
            const u = document.getElementById('login-user').value;
            const p = document.getElementById('login-pass').value;
            try {
                const res = await fetch('/api/login', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ username: u, password: p })
                });
                const data = await res.json();
                if (data.status === 'success') {
                    authToken = data.token;
                    localStorage.setItem('km_token', authToken);
                    alert('Admin Login Successful!');
                    closeLogin();
                } else {
                    alert(data.detail || 'Login failed');
                }
            } catch (e) {
                alert('Login error');
            }
        }

        init();
    </script>
</body>
</html>
    """

@app.post("/api/login")
def login(req: LoginRequest):
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE username = ?", (req.username,))
    user = cursor.fetchone()
    if not user or not verify_password(req.password, user["password_hash"]):
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid username or password")
    token = secrets.token_hex(32)
    cursor.execute("INSERT INTO sessions (token, username, role) VALUES (?, ?, ?)", (token, user["username"], user["role"]))
    conn.commit()
    conn.close()
    return {"status": "success", "token": token, "role": user["role"], "message": "Login successful"}

@app.get("/api/menu")
def get_menu():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM menu_items")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

@app.post("/api/orders")
def create_order(order: OrderCreate):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO orders (customer_name, order_type, total_amount) VALUES (?, ?, ?)",
        (order.customer_name, order.order_type, order.total_amount)
    )
    order_id = cursor.lastrowid
    for item in order.items:
        cursor.execute(
            "INSERT INTO order_items (order_id, item_name, quantity, price) VALUES (?, ?, ?, ?)",
            (order_id, item.name, item.quantity, item.price)
        )
    conn.commit()
    conn.close()
    return {"status": "success", "order_id": order_id, "message": "Cloud bill generated securely!"}

@app.put("/api/orders/{order_id}")
def update_order(order_id: int, payload: OrderUpdate, admin: str = Depends(verify_admin)):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Bill not found")
    cursor.execute(
        "UPDATE orders SET total_amount = ?, edit_reason = ? WHERE id = ?",
        (payload.total_amount, payload.reason, order_id)
    )
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Bill updated securely by admin"}

@app.get("/api/reports/sales")
def get_sales_report():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 50")
    orders = cursor.fetchall()
    conn.close()
    return [dict(r) for r in orders]

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port)
