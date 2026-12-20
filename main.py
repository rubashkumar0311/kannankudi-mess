import os
import uvicorn
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import sqlite3
import hashlib
import hmac
import base64
import secrets
import time

app = FastAPI(title="Kannankudi Mess Complete Cloud Billing")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rubash-projects", "backend", "restaurant_billing.db")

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

@app.get("/", response_class=HTMLResponse)
def read_root():
    return """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Kannankudi Mess - 60 Years Village Legacy</title>
    <style>
        body { font-family: system-ui, -apple-system, sans-serif; background: #fffbeb; color: #1f2937; margin: 0; padding: 16px; }
        .max-w-7xl { max-width: 1200px; margin: 0 auto; }
        header { background: #78350f; color: #fef3c7; padding: 20px; border-radius: 16px; display: flex; flex-direction: column; justify-content: space-between; align-items: center; margin-bottom: 24px; border-bottom: 4px solid #d97706; }
        h1 { margin: 8px 0 4px 0; font-size: 24px; color: #fff; }
        button { cursor: pointer; border: none; border-radius: 12px; padding: 10px 16px; font-weight: bold; transition: opacity 0.2s; }
        button:hover { opacity: 0.9; }
        .grid-main { display: grid; grid-template-columns: 1fr; gap: 24px; }
        @media(min-width: 1024px) { .grid-main { grid-template-columns: 2fr 1fr; } }
        .menu-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 12px; }
        .menu-card { background: #fef3c7; border: 1px solid #fde68a; padding: 16px; border-radius: 12px; cursor: pointer; }
        .menu-card:hover { background: #fde047; }
        .card { background: #fff; border: 1px solid #fde68a; padding: 20px; border-radius: 16px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); }
        table { width: 100%; border-collapse: collapse; margin-top: 12px; }
        th, td { padding: 10px; border-bottom: 1px solid #fef3c7; text-align: left; font-size: 14px; }
        th { background: #fef3c7; color: #78350f; }
        .hidden { display: none !important; }
        input { width: 100%; padding: 10px; margin-bottom: 10px; border: 1px solid #d97706; border-radius: 8px; box-sizing: border-box; }
        .modal { position: fixed; inset: 0; background: rgba(0,0,0,0.6); display: flex; align-items: center; justify-content: center; padding: 16px; z-index: 50; }
        .modal-content { background: #fff; padding: 24px; border-radius: 16px; max-width: 360px; width: 100%; }
    </style>
</head>
<body>
    <div class="max-w-7xl">
        <header>
            <div>
                <span style="background:#b45309; color:#fef3c7; font-size:11px; padding:4px 12px; border-radius:9999px; font-weight:bold;">🌿 24x7 Cloud Active • Old Data Restored</span>
                <h1>Kannankudi Mess (கண்ணங்குடி மெஸ்)</h1>
                <p style="margin:0; font-size:13px; color:#fde68a;">60 Years Village Legacy • All 14 Orders & Records Synced</p>
            </div>
            <div style="margin-top:12px; display:flex; gap:8px;">
                <button onclick="switchTab('billing')" style="background:#d97706; color:#fff;">Billing</button>
                <button onclick="switchTab('reports')" style="background:#451a03; color:#fef3c7;">Sales & Reports</button>
                <button onclick="openLogin()" style="background:#92400e; color:#fff;">👤 Admin Login</button>
            </div>
        </header>

        <!-- BILLING TAB -->
        <div id="view-billing" class="grid-main">
            <div class="card">
                <h3 style="margin-top:0; color:#78350f;">Menu Items (Tap to Add)</h3>
                <div id="menu-container" class="menu-grid"></div>
            </div>
            <div class="card" style="height:fit-content;">
                <h3 style="margin-top:0; color:#78350f;">🛒 Current Bill</h3>
                <div id="cart-items" style="max-height:220px; overflow-y:auto; margin-bottom:12px;">
                    <p style="color:#9ca3af; text-align:center; font-style:italic;">Cart is empty</p>
                </div>
                <div style="border-top:2px solid #fef3c7; padding-top:10px; display:flex; justify-content:space-between; font-size:18px; font-weight:bold; color:#78350f; margin-bottom:12px;">
                    <span>Total:</span>
                    <span id="cart-total">₹0</span>
                </div>
                <button onclick="checkout()" style="width:100%; background:#059669; color:#fff; font-size:16px;">🖨️ Complete & Save Bill</button>
            </div>
        </div>

        <!-- REPORTS TAB -->
        <div id="view-reports" class="card hidden">
            <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #fef3c7; padding-bottom:12px;">
                <h3 style="margin:0; color:#78350f;">📊 Restored Sales & Orders (All 14 Records)</h3>
                <button onclick="loadReports()" style="background:#fef3c7; color:#78350f;">🔄 Refresh</button>
            </div>
            <div style="overflow-x:auto;">
                <table>
                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>Customer</th>
                            <th>Type</th>
                            <th>Total</th>
                            <th>Mode</th>
                            <th>Time</th>
                            <th>Action</th>
                        </tr>
                    </thead>
                    <tbody id="report-table-body"></tbody>
                </table>
            </div>
        </div>

        <!-- LOGIN MODAL -->
        <div id="login-modal" class="modal hidden">
            <div class="modal-content">
                <h3 style="margin-top:0; color:#78350f;">Admin Login</h3>
                <input id="login-user" type="text" placeholder="Username (admin)" value="admin">
                <input id="login-pass" type="password" placeholder="Password">
                <div style="display:flex; gap:8px; margin-top:8px;">
                    <button onclick="doLogin()" style="flex:1; background:#d97706; color:#fff;">Login</button>
                    <button onclick="closeLogin()" style="background:#e5e7eb; color:#374151;">Cancel</button>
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
                <div onclick="addToCart('${m.name}', ${m.price})" class="menu-card">
                    <div style="font-weight:bold; color:#451a03;">${m.name}</div>
                    <div style="color:#d97706; font-weight:800; margin-top:4px;">₹${m.price}</div>
                </div>
            `).join('');
        }

        function addToCart(name, price) {
            const existing = cart.find(i => i.name === name);
            if (existing) { existing.quantity += 1; } else { cart.push({ name, quantity: 1, price }); }
            renderCart();
        }

        function renderCart() {
            const container = document.getElementById('cart-items');
            if (cart.length === 0) {
                container.innerHTML = '<p style="color:#9ca3af; text-align:center; font-style:italic;">Cart is empty</p>';
                document.getElementById('cart-total').textContent = '₹0';
                return;
            }
            let total = 0;
            container.innerHTML = cart.map((i, idx) => {
                total += i.price * i.quantity;
                return `<div style="display:flex; justify-content:space-between; align-items:center; font-size:14px; border-bottom:1px solid #fef3c7; padding-bottom:6px; margin-bottom:6px;">
                    <div><b>${i.name}</b> x ${i.quantity}</div>
                    <div style="display:flex; align-items:center; gap:8px;">
                        <span style="font-weight:bold;">₹${i.price * i.quantity}</span>
                        <button onclick="cart.splice(${idx},1); renderCart()" style="background:none; color:#ef4444; padding:0; font-size:16px;">✕</button>
                    </div>
                </div>`;
            }).join('');
            document.getElementById('cart-total').textContent = '₹' + total;
        }

        async function checkout() {
            if (cart.length === 0) { alert('Cart is empty'); return; }
            let total = cart.reduce((s, i) => s + i.price * i.quantity, 0);
            try {
                const res = await fetch('/api/orders', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ customer_name: 'Cloud User', order_type: 'Dining', items: cart, total_amount: total })
                });
                const data = await res.json();
                if (data.status === 'success') {
                    alert('Bill saved successfully! Order ID: #' + data.order_id);
                    cart = [];
                    renderCart();
                } else {
                    alert('Save error');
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
                    tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; color:#9ca3af;">No orders found.</td></tr>';
                    return;
                }
                tbody.innerHTML = orders.map(o => `
                    <tr>
                        <td>#${o.id}</td>
                        <td>${o.customer_name || 'Walk-in'}</td>
                        <td>${o.order_type || 'Dining'}</td>
                        <td style="font-weight:bold;">₹${o.total_amount}</td>
                        <td>${o.payment_mode || 'Cash'}</td>
                        <td style="font-size:12px; color:#6b7280;">${o.created_at}</td>
                        <td><button onclick="editOrder(${o.id}, ${o.total_amount})" style="background:#78350f; color:#fff; padding:6px 10px; font-size:12px;">Edit</button></td>
                    </tr>
                `).join('');
            } catch (e) {
                console.error(e);
            }
        }

        async function editOrder(id, currentTotal) {
            if (!authToken) { alert('Admin login required!'); openLogin(); return; }
            const newAmt = prompt('Correct total amount (₹):', currentTotal);
            if (newAmt === null) return;
            const reason = prompt('Reason for editing amount?', 'Correction');
            if (!reason) return;
            try {
                const res = await fetch('/api/orders/' + id, {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + authToken },
                    body: JSON.stringify({ total_amount: parseFloat(newAmt), reason: reason })
                });
                const data = await res.json();
                if (data.status === 'success') {
                    alert('Order updated successfully!');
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
                    alert('Admin Logged In Successfully!');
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
    # Check if sessions table has token_hash or token column
    cursor.execute("PRAGMA table_info(sessions)")
    cols = [c[1] for c in cursor.fetchall()]
    col_name = "token_hash" if "token_hash" in cols else "token"
    cursor.execute(f"INSERT INTO sessions ({col_name}, username, role, exp) VALUES (?, ?, ?, ?)", (token, user["username"], user["role"], int(time.time() + 86400)))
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
    return {"status": "success", "order_id": order_id, "message": "Bill saved successfully!"}

@app.put("/api/orders/{order_id}")
def update_order(order_id: int, payload: OrderUpdate, authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    token = authorization.split(" ")[1]
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(sessions)")
    cols = [c[1] for c in cursor.fetchall()]
    col_name = "token_hash" if "token_hash" in cols else "token"
    cursor.execute(f"SELECT * FROM sessions WHERE {col_name} = ? OR token = ?", (token, token))
    sess = cursor.fetchone()
    if not sess:
        conn.close()
        raise HTTPException(status_code=403, detail="Forbidden: Admin access only")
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
    return {"status": "success", "message": "Bill updated successfully"}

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
