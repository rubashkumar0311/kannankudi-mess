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
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            type TEXT DEFAULT 'regular',  -- 'regular' or 'one-time'
            total_debit REAL DEFAULT 0.0,
            total_advance REAL DEFAULT 0.0,
            net_balance REAL DEFAULT 0.0,
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS vendors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            contact TEXT,
            category TEXT,  -- 'supplier', 'worker', 'other'
            total_credit REAL DEFAULT 0.0,
            total_paid REAL DEFAULT 0.0,
            net_balance REAL DEFAULT 0.0,
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS customer_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            order_id INTEGER,
            amount REAL,
            payment_type TEXT,  -- 'advance', 'partial', 'full', 'settlement'
            payment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            notes TEXT DEFAULT '',
            FOREIGN KEY (customer_id) REFERENCES customers (id),
            FOREIGN KEY (order_id) REFERENCES orders (id)
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS vendor_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vendor_id INTEGER,
            amount REAL,
            transaction_type TEXT,  -- 'credit', 'payment', 'settlement'
            transaction_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            notes TEXT DEFAULT '',
            FOREIGN KEY (vendor_id) REFERENCES vendors (id)
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS worker_salaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            worker_name TEXT NOT NULL,
            designation TEXT,
            daily_wage REAL,
            days_worked INTEGER DEFAULT 0,
            total_earnings REAL DEFAULT 0.0,
            paid_amount REAL DEFAULT 0.0,
            pending_amount REAL DEFAULT 0.0,
            payment_status TEXT DEFAULT 'pending',  -- 'pending', 'partial', 'full'
            payment_date TIMESTAMP,
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    
    # Ensure existing tables have the right schema
    cursor.execute("PRAGMA table_info(users)")
    cols = [c[1] for c in cursor.fetchall()]
    if "role" not in cols:
        cursor.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'admin'")
    
    cursor.execute("PRAGMA table_info(orders)")
    cols = [c[1] for c in cursor.fetchall()]
    if "edit_reason" not in cols:
        cursor.execute("ALTER TABLE orders ADD COLUMN edit_reason TEXT DEFAULT ''")
    
    # Migrate existing data: copy from old sessions table if needed
    cursor.execute("SELECT COUNT(*) FROM customers")
    if cursor.fetchone()[0] == 0:
        # Insert default admin customer if none exist
        cursor.execute("INSERT INTO customers (name, phone, type) VALUES (?, ?, ?)", ("Admin", "", "regular"))
        conn.commit()
    
    cursor.execute("SELECT COUNT(*) FROM vendors")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO vendors (name, category) VALUES (?, ?)", ("Kannankudi Mess", "supplier"))
        conn.commit()
    
    cursor.execute("SELECT COUNT(*) FROM worker_salaries")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO worker_salaries (worker_name, designation, daily_wage) VALUES (?, ?, ?)", ("Head Chef", "Chef", 1500.0))
        conn.commit()
    
    # Initialize existing orders with balance info if needed
    cursor.execute("SELECT COUNT(*) FROM orders")
    order_count = cursor.fetchone()[0]
    if order_count > 0 and cursor.execute("SELECT COUNT(*) FROM customer_payments").fetchone()[0] == 0:
        # Initialize payments for existing orders as 'none'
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

class CustomerCreate(BaseModel):
    name: str
    phone: Optional[str] = ""
    type: str = "regular"  -- 'regular' or 'one-time'

class CustomerPayment(BaseModel):
    customer_id: int
    order_id: Optional[int] = None
    amount: float
    payment_type: str = "partial"  -- 'advance', 'partial', 'full', 'settlement'
    notes: Optional[str] = ""

class VendorCreate(BaseModel):
    name: str
    contact: Optional[str] = ""
    category: str = "supplier"  -- 'supplier', 'worker', 'other'

class WorkerSalary(BaseModel):
    worker_name: str
    designation: str
    daily_wage: float
    days_worked: int = 0
    notes: Optional[str] = ""

class AdminVerify(Header):
    authorization: Optional[str] = Header(None)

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

def get_db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def verify_admin(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    token = authorization.split(" ")[1]
    conn = get_db()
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
    <style>
        body { font-family: system-ui, -apple-system, sans-serif; background: #fffbeb; color: #1f2937; margin: 0; padding: 16px; }
        .max-w-7xl { max-width: 1200px; margin: 0 auto; }
        header { background: #78350f; color: #fef3c7; padding: 20px; border-radius: 16px; display: flex; flex-direction: column; justify-content: space-between; align-items: center; margin-bottom: 24px; border-bottom: 4px solid #d97706; }
        h1 { margin: 8px 0 4px 0; font-size: 24px; color: #fff; }
        button { cursor: pointer; border: none; border-radius: 12px; padding: 10px 16px; font-weight: bold; transition: opacity 0.2s; }
        button:hover { opacity: 0.9; }
        .grid-main { display: grid; grid-template-columns: 1fr; gap: 24px; }
        @media(min-width: 1024px) { .grid-main { grid-template-columns: 2fr 1fr; } }
        .card { background: #fff; border: 1px solid #fde68a; padding: 20px; border-radius: 16px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); margin-bottom: 16px; }
        table { width: 100%; border-collapse: collapse; margin-top: 12px; }
        th, td { padding: 10px; border-bottom: 1px solid #fef3c7; text-align: left; font-size: 14px; }
        th { background: #fef3c7; color: #78350f; }
        .hidden { display: none !important; }
        input { width: 100%; padding: 10px; margin-bottom: 10px; border: 1px solid #d97706; border-radius: 8px; box-sizing: border-box; }
        .modal { position: fixed; inset: 0; background: rgba(0,0,0,0.6); display: flex; align-items: center; justify-content: center; padding: 16px; z-index: 50; }
        .modal-content { background: #fff; padding: 24px; border-radius: 16px; max-width: 400px; width: 100%; }
        .status-good { color: #16a34a; font-weight: bold; }
        .status-bad { color: #dc2626; font-weight: bold; }
    </style>
</head>
<body>
    <div class="max-w-7xl">
        <header>
            <div>
                <span style="background:#b45309; color:#fef3c7; font-size:11px; padding:4px 12px; border-radius:9999px; font-weight:bold;">🌿 24x7 Cloud Active • Full Management</span>
                <h1>Kannankudi Mess (கண்ணங்குடி மெஸ்)</h1>
                <p style="margin:0; font-size:13px; color:#fde68a;">60 Years Village Legacy • Customer, Vendor & Worker Management</p>
            </div>
            <div style="margin-top:12px; display:flex; gap:8px;">
                <button onclick="switchTab('billing')" style="background:#d97706; color:#fff;">Billing</button>
                <button onclick="switchTab('customers')" style="background:#451a03; color:#fef3c7;">Customers</button>
                <button onclick="switchTab('vendors')" style="background:#451a03; color:#fef3c7;">Vendors/Suppliers</button>
                <button onclick="switchTab('workers')" style="background:#451a03; color:#fef3c7;">Workers/Payroll</button>
                <button onclick="openLogin()" style="background:#92400e; color:#fff;">👤 Admin</button>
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

        <!-- CUSTOMERS TAB -->
        <div id="view-customers" class="card hidden">
            <div style="display:flex; justify-between; align-items:center; border-bottom:1px solid #fef3c7; padding-bottom:12px;">
                <h3 style="margin:0; color:#78350f;">👥 Customer Management</h3>
                <button onclick="openCustomerModal()" style="background:#d97706; color:#fff; padding:8px 16px; font-size:14px;">Add Customer</button>
            </div>
            <div style="overflow-x:auto;">
                <table>
                    <thead>
                        <tr>
                            <th>Name</th>
                            <th>Phone</th>
                            <th>Type</th>
                            <th>Total Debit</th>
                            <th>Total Advance</th>
                            <th>Net Balance</th>
                            <th>Action</th>
                        </tr>
                    </thead>
                    <tbody id="customer-table-body"></tbody>
                </table>
            </div>
        </div>

        <!-- VENDORS TAB -->
        <div id="view-vendors" class="card hidden">
            <div style="display:flex; justify-between; align-items:center; border-bottom:1px solid #fef3c7; padding-bottom:12px;">
                <h3 style="margin:0; color:#78350f;">📦 Vendor/Supplier Management</h3>
                <button onclick="openVendorModal()" style="background:#d97706; color:#fff; padding:8px 16px; font-size:14px;">Add Vendor</button>
            </div>
            <div style="overflow-x:auto;">
                <table>
                    <thead>
                        <tr>
                            <th>Name</th>
                            <th>Category</th>
                            <th>Total Credit</th>
                            <th>Total Paid</th>
                            <th>Net Balance</th>
                            <th>Action</th>
                        </tr>
                    </thead>
                    <tbody id="vendor-table-body"></tbody>
                </table>
            </div>
        </div>

        <!-- WORKERS TAB -->
        <div id="view-workers" class="card hidden">
            <div style="display:flex; justify-between; align-items:center; border-bottom:1px solid #fef3c7; padding-bottom:12px;">
                <h3 style="margin:0; color:#78350f;">👷 Worker Payroll Management</h3>
                <button onclick="openWorkerModal()" style="background:#d97706; color:#fff; padding:8px 16px; font-size:14px;">Add Worker</button>
            </div>
            <div style="overflow-x:auto;">
                <table>
                    <thead>
                        <tr>
                            <th>Name</th>
                            <th>Designation</th>
                            <th>Daily Wage</th>
                            <th>Days Worked</th>
                            <th>Total Earned</th>
                            <th>Paid</th>
                            <th>Pending</th>
                            <th>Status</th>
                            <th>Action</th>
                        </tr>
                    </thead>
                    <tbody id="worker-table-body"></tbody>
                </table>
            </div>
        </div>

        <!-- LOGIN MODAL -->
        <div id="login-modal" class="modal hidden">
            <div class="modal-content">
                <h3 style="margin-top:0; color:#78350f;">Admin Login</h3>
                <input id="login-user" type="text" placeholder="Username (admin)" value="admin">
                <input id="login-pass" type="password" placeholder="Password (admin123)">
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
                await loadCustomers();
                await loadVendors();
                await loadWorkers();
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
                    // Also create a customer payment record if customer name provided
                    if (document.getElementById('customer-name').value) {
                        await saveCustomerPayment(document.getElementById('customer-name').value, data.order_id, total, 'partial');
                    }
                    alert('Bill saved successfully! Order ID: #' + data.order_id);
                    cart = [];
                    renderCart();
                    loadCustomers();
                } else {
                    alert('Save error');
                }
            } catch (e) {
                alert('Connection error');
            }
        }

        async function saveCustomerPayment(customerName, orderId, amount, paymentType) {
            try {
                const res = await fetch('/api/customer-payments', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ customer_name: customerName, order_id: orderId, amount: amount, payment_type: paymentType })
                });
                const data = await res.json();
                if (data.status === 'success') {
                    // Recalculate customer balance
                    await loadCustomers();
                }
                return data;
            } catch (e) {
                console.error(e);
                return { status: 'error' };
            }
        }

        function switchTab(tab) {
            document.getElementById('view-billing').classList.toggle('hidden', tab !== 'billing');
            document.getElementById('view-customers').classList.toggle('hidden', tab !== 'customers');
            document.getElementById('view-vendors').classList.toggle('hidden', tab !== 'vendors');
            document.getElementById('view-workers').classList.toggle('hidden', tab !== 'workers');
            if (tab === 'customers') loadCustomers();
            if (tab === 'vendors') loadVendors();
            if (tab === 'workers') loadWorkers();
        }

        async function loadCustomers() {
            try {
                const res = await fetch('/api/customers');
                const customers = await res.json();
                const tbody = document.getElementById('customer-table-body');
                if (customers.length === 0) {
                    tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; color:#9ca3af;">No customers found.</td></tr>';
                    return;
                }
                tbody.innerHTML = customers.map(c => {
                    const netBalance = parseFloat(c.total_debit) - parseFloat(c.total_advance);
                    const balanceClass = netBalance >= 0 ? 'status-good' : 'status-bad';
                    return `
                        <tr>
                            <td>${c.name}</td>
                            <td>${c.phone || '-'}</td>
                            <td>${c.type}</td>
                            <td>₹${parseFloat(c.total_debit).toFixed(2)}</td>
                            <td>₹${parseFloat(c.total_advance).toFixed(2)}</td>
                            <td><span class="${balanceClass}" style="font-weight:bold;">₹${netBalance.toFixed(2)}</span></td>
                            <td>
                                <button onclick="openCustomerDetailModal(${c.id})" style="background:#78350f; color:#fff; padding:4px 8px; font-size:12px;">View</button>
                            </td>
                        </tr>
                    `;
                }).join('');
            } catch (e) {
                console.error(e);
            }
        }

        async function loadVendors() {
            try {
                const res = await fetch('/api/vendors');
                const vendors = await res.json();
                const tbody = document.getElementById('vendor-table-body');
                if (vendors.length === 0) {
                    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center; color:#9ca3af;">No vendors found.</td></tr>';
                    return;
                }
                tbody.innerHTML = vendors.map(v => {
                    const netBalance = parseFloat(v.total_credit) - parseFloat(v.total_paid);
                    const balanceClass = netBalance >= 0 ? 'status-good' : 'status-bad';
                    return `
                        <tr>
                            <td>${v.name}</td>
                            <td>${v.category}</td>
                            <td>₹${parseFloat(v.total_credit).toFixed(2)}</td>
                            <td>₹${parseFloat(v.total_paid).toFixed(2)}</td>
                            <td><span class="${balanceClass}" style="font-weight:bold;">₹${netBalance.toFixed(2)}</span></td>
                            <td>
                                <button onclick="openVendorDetailModal(${v.id})" style="background:#78350f; color:#fff; padding:4px 8px; font-size:12px;">View</button>
                            </td>
                        </tr>
                    `;
                }).join('');
            } catch (e) {
                console.error(e);
            }
        }

        async function loadWorkers() {
            try {
                const res = await fetch('/api/worker-salaries');
                const workers = await res.json();
                const tbody = document.getElementById('worker-table-body');
                if (workers.length === 0) {
                    tbody.innerHTML = '<tr><td colspan="9" style="text-align:center; color:#9ca3af;">No workers found.</td></tr>';
                    return;
                }
                tbody.innerHTML = workers.map(w => {
                    const pending = parseFloat(w.total_earnings) - parseFloat(w.paid_amount);
                    const statusClass = w.payment_status === 'full' ? 'status-good' : w.payment_status === 'partial' ? 'status-bad' : '';
                    return `
                        <tr>
                            <td>${w.worker_name}</td>
                            <td>${w.designation}</td>
                            <td>₹${parseFloat(w.daily_wage).toFixed(2)}</td>
                            <td>${w.days_worked}</td>
                            <td>₹${parseFloat(w.total_earnings).toFixed(2)}</td>
                            <td>₹${parseFloat(w.paid_amount).toFixed(2)}</td>
                            <td>₹${parseFloat(pending).toFixed(2)}</td>
                            <td><span class="${statusClass}" style="font-weight:bold;">${w.payment_status}</span></td>
                            <td>
                                <button onclick="openWorkerDetailModal(${w.id})" style="background:#78350f; color:#fff; padding:4px 8px; font-size:12px;">View</button>
                            </td>
                        </tr>
                    `;
                }).join('');
            } catch (e) {
                console.error(e);
            }
        }

        function openCustomerModal(customerId = '') {
            const modal = document.getElementById('customer-modal');
            const form = document.getElementById('customer-form');
            if (customerId) {
                // Fetch existing customer and populate form
                fetch(`/api/customers/${customerId}`)
                    .then(res => res.json())
                    .then(c => {
                        document.getElementById('customer-id').value = c.id;
                        document.getElementById('cust-name').value = c.name;
                        document.getElementById('cust-phone').value = c.phone || '';
                        document.getElementById('cust-type').value = c.type;
                    });
                modal.classList.remove('hidden');
            } else {
                form.reset();
                document.getElementById('customer-id').value = '';
                modal.classList.remove('hidden');
            }
        }

        function closeCustomerModal() {
            document.getElementById('customer-modal').classList.add('hidden');
        }

        function openCustomerDetailModal(customerId) {
            fetch(`/api/customers/${customerId}`)
                .then(res => res.json())
                .then(c => {
                    const netBalance = parseFloat(c.total_debit) - parseFloat(c.total_advance);
                    document.getElementById('detail-name').innerText = c.name;
                    document.getElementById('detail-phone').innerText = c.phone || '-';
                    document.getElementById('detail-type').innerText = c.type;
                    document.getElementById('detail-debit').innerText = '₹' + parseFloat(c.total_debit).toFixed(2);
                    document.getElementById('detail-advance').innerText = '₹' + parseFloat(c.total_advance).toFixed(2);
                    document.getElementById('detail-balance').innerText = '<span class="status-' + (netBalance >= 0 ? 'good' : 'bad') + '>' + '₹' + netBalance.toFixed(2) + '</span>';
                    document.getElementById('customer-detail-modal').classList.remove('hidden');
                });
        }

        function closeCustomerDetailModal() {
            document.getElementById('customer-detail-modal').classList.add('hidden');
        }

        function openVendorModal(vendorId = '') {
            const modal = document.getElementById('vendor-modal');
            const form = document.getElementById('vendor-form');
            if (vendorId) {
                fetch(`/api/vendors/${vendorId}`)
                    .then(res => res.json())
                    .then(v => {
                        document.getElementById('vendor-id').value = v.id;
                        document.getElementById('v-name').value = v.name;
                        document.getElementById('v-contact').value = v.contact || '';
                        document.getElementById('v-category').value = v.category;
                    });
                modal.classList.remove('hidden');
            } else {
                form.reset();
                document.getElementById('vendor-id').value = '';
                modal.classList.remove('hidden');
            }
        }

        function closeVendorModal() {
            document.getElementById('vendor-modal').classList.add('hidden');
        }

        function openVendorDetailModal(vendorId) {
            fetch(`/api/vendors/${vendorId}`)
                .then(res => res.json())
                .then(v => {
                    const netBalance = parseFloat(v.total_credit) - parseFloat(v.total_paid);
                    document.getElementById('v-detail-name').innerText = v.name;
                    document.getElementById('v-detail-category').innerText = v.category;
                    document.getElementById('v-detail-credit').innerText = '₹' + parseFloat(v.total_credit).toFixed(2);
                    document.getElementById('v-detail-paid').innerText = '₹' + parseFloat(v.total_paid).toFixed(2);
                    document.getElementById('v-detail-balance').innerText = '<span class="status-' + (netBalance >= 0 ? 'good' : 'bad') + '>' + '₹' + netBalance.toFixed(2) + '</span>';
                    document.getElementById('vendor-detail-modal').classList.remove('hidden');
                });
        }

        function closeVendorDetailModal() {
            document.getElementById('vendor-detail-modal').classList.add('hidden');
        }

        function openWorkerModal(workerId = '') {
            const modal = document.getElementById('worker-modal');
            const form = document.getElementById('worker-form');
            if (workerId) {
                fetch(`/api/worker-salaries/${workerId}`)
                    .then(res => res.json())
                    .then(w => {
                        document.getElementById('worker-id').value = w.id;
                        document.getElementById('w-name').value = w.worker_name;
                        document.getElementById('w-designation').value = w.designation;
                        document.getElementById('w-daily-wage').value = w.daily_wage;
                        document.getElementById('w-days-worked').value = w.days_worked;
                        document.getElementById('w-payment-status').value = w.payment_status;
                    });
                modal.classList.remove('hidden');
            } else {
                form.reset();
                document.getElementById('worker-id').value = '';
                modal.classList.remove('hidden');
            }
        }

        function closeWorkerModal() {
            document.getElementById('worker-modal').classList.add('hidden');
        }

        function openWorkerDetailModal(workerId) {
            fetch(`/api/worker-salaries/${workerId}`)
                .then(res => res.json())
                .then(w => {
                    const pending = parseFloat(w.total_earnings) - parseFloat(w.paid_amount);
                    document.getElementById('w-detail-name').innerText = w.worker_name;
                    document.getElementById('w-detail-designation').innerText = w.designation;
                    document.getElementById('w-detail-daily-wage').innerText = '₹' + parseFloat(w.daily_wage).toFixed(2);
                    document.getElementById('w-detail-days-worked').innerText = w.days_worked;
                    document.getElementById('w-detail-earnings').innerText = '₹' + parseFloat(w.total_earnings).toFixed(2);
                    document.getElementById('w-detail-paid').innerText = '₹' + parseFloat(w.paid_amount).toFixed(2);
                    document.getElementById('w-detail-pending').innerText = '₹' + parseFloat(pending).toFixed(2);
                    document.getElementById('w-detail-status').innerText = w.payment_status;
                    document.getElementById('worker-detail-modal').classList.remove('hidden');
                });
        }

        function closeWorkerDetailModal() {
            document.getElementById('worker-detail-modal').classList.add('hidden');
        }

        function doLogin() {
            const u = document.getElementById('login-user').value;
            const p = document.getElementById('login-pass').value;
            fetch('/api/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username: u, password: p })
            })
            .then(res => res.json())
            .then(data => {
                if (data.status === 'success') {
                    authToken = data.token;
                    localStorage.setItem('km_token', authToken);
                    alert('Admin Logged In Successfully!');
                    closeLogin();
                } else {
                    alert(data.detail || 'Login failed');
                }
            })
            .catch(e => alert('Login error'));
        }

        function addExpense() {
            // Simple expense logging - can be expanded
            const reason = document.getElementById('exp-reason').value;
            const amount = parseFloat(document.getElementById('exp-amount').value);
            if (!reason || isNaN(amount)) {
                alert('Please fill in all fields');
                return;
            }
            fetch('/api/expenses', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ reason, amount })
            })
            .then(res => res.json())
            .then(data => {
                if (data.status === 'success') {
                    alert('Expense logged');
                    document.getElementById('exp-reason').value = '';
                    document.getElementById('exp-amount').value = '';
                    loadVendors(); // Refresh vendors to show new transaction
                }
            });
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

class CustomerCreate(BaseModel):
    name: str
    phone: Optional[str] = ""
    type: str = "regular"

class CustomerPayment(BaseModel):
    customer_name: str
    order_id: Optional[int] = None
    amount: float
    payment_type: str = "partial"

class VendorCreate(BaseModel):
    name: str
    contact: Optional[str] = ""
    category: str = "supplier"

class WorkerSalaryCreate(BaseModel):
    worker_name: str
    designation: str
    daily_wage: float
    days_worked: int = 0

@app.get("/api/menu")
def get_menu():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM menu_items")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

@app.post("/api/login")
def login(req: LoginRequest):
    conn = get_db()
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

@app.get("/api/customers")
def get_customers():
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM customers")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

@app.post("/api/customers")
def create_customer(c: CustomerCreate):
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("INSERT INTO customers (name, phone, type) VALUES (?, ?, ?)", (c.name, c.phone, c.type))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Customer added successfully"}

@app.put("/api/customers/{customer_id}")
def update_customer(customer_id: int, c: CustomerCreate):
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("UPDATE customers SET name = ?, phone = ?, type = ? WHERE id = ?", (c.name, c.phone, c.type, customer_id))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Customer updated successfully"}

@app.post("/api/customer-payments")
def create_customer_payment(p: CustomerPayment):
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    # Calculate new balances
    cursor.execute("SELECT total_debit, total_advance, net_balance FROM customers WHERE id = ?", (p.customer_id,))
    customer = cursor.fetchone()
    if not customer:
        conn.close()
        raise HTTPException(status_code=404, detail="Customer not found")
    
    new_debit = parseFloat(customer[0]) + parseFloat(p.amount) if p.payment_type == 'advance' else parseFloat(customer[0])
    new_advance = parseFloat(customer[1]) + parseFloat(p.amount) if p.payment_type in ['advance', 'partial'] else parseFloat(customer[1])
    new_net = parseFloat(customer[2]) + (parseFloat(p.amount) if p.payment_type in ['advance', 'partial'] else 0)
    
    cursor.execute("UPDATE customers SET total_debit = ?, total_advance = ?, net_balance = ? WHERE id = ?", 
                   (new_debit, new_advance, new_net, p.customer_id))
    
    cursor.execute("INSERT INTO customer_payments (customer_id, order_id, amount, payment_type) VALUES (?, ?, ?, ?)",
                   (p.customer_id, p.order_id, p.amount, p.payment_type))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Payment recorded successfully"}

@app.get("/api/vendors")
def get_vendors():
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM vendors")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

@app.post("/api/vendors")
def create_vendor(v: VendorCreate):
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("INSERT INTO vendors (name, contact, category) VALUES (?, ?, ?)", (v.name, v.contact, v.category))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Vendor added successfully"}

@app.put("/api/vendors/{vendor_id}")
def update_vendor(vendor_id: int, v: VendorCreate):
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("UPDATE vendors SET name = ?, contact = ?, category = ? WHERE id = ?", (v.name, v.contact, v.category, vendor_id))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Vendor updated successfully"}

@app.post("/api/vendor-transactions")
def create_vendor_transaction(vendor_id: int, amount: float, transaction_type: str):
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    # Update vendor balances
    cursor.execute("SELECT total_credit, total_paid, net_balance FROM vendors WHERE id = ?", (vendor_id,))
    vendor = cursor.fetchone()
    if not vendor:
        conn.close()
        raise HTTPException(status_code=404, detail="Vendor not found")
    
    if transaction_type == 'credit':
        new_credit = parseFloat(vendor[0]) + parseFloat(amount)
        new_net = parseFloat(vendor[2]) + parseFloat(amount)
        new_paid = parseFloat(vendor[1])
    elif transaction_type == 'payment':
        new_credit = parseFloat(vendor[0])
        new_net = parseFloat(vendor[2]) - parseFloat(amount)
        new_paid = parseFloat(vendor[1]) + parseFloat(amount)
    else:  # settlement
        new_credit = parseFloat(vendor[0])
        new_net = parseFloat(vendor[2])
        new_paid = parseFloat(vendor[1])
    
    cursor.execute("UPDATE vendors SET total_credit = ?, total_paid = ?, net_balance = ? WHERE id = ?",
                   (new_credit, new_paid, new_net, vendor_id))
    
    cursor.execute("INSERT INTO vendor_transactions (vendor_id, amount, transaction_type) VALUES (?, ?, ?)",
                   (vendor_id, amount, transaction_type))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Transaction recorded successfully"}

@app.get("/api/worker-salaries")
def get_worker_salaries():
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM worker_salaries")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

@app.post("/api/worker-salaries")
def create_worker_salary(w: WorkerSalaryCreate):
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    total_earnings = parseFloat(w.daily_wage) * parseFloat(w.days_worked)
    cursor.execute("INSERT INTO worker_salaries (worker_name, designation, daily_wage, days_worked, total_earnings, paid_amount, pending_amount, payment_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (w.worker_name, w.designation, w.daily_wage, w.days_worked, total_earnings, 0.0, total_earnings, 'pending'))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Worker salary record created successfully"}

@app.put("/api/worker-salaries/{worker_id}")
def update_worker_salary(worker_id: int, w: WorkerSalaryCreate):
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    total_earnings = parseFloat(w.daily_wage) * parseFloat(w.days_worked)
    pending = total_earnings - 0.0  # pending amount
    
    # Determine payment status
    if w.days_worked > 0 and pending <= 0:
        payment_status = 'full'
    elif pending > 0:
        payment_status = 'partial'
    else:
        payment_status = 'pending'
    
    cursor.execute("UPDATE worker_salaries SET worker_name = ?, designation = ?, daily_wage = ?, days_worked = ?, total_earnings = ?, paid_amount = ?, pending_amount = ?, payment_status = ? WHERE id = ?",
                   (w.worker_name, w.designation, w.daily_wage, w.days_worked, total_earnings, 0.0, pending, payment_status, worker_id))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Worker salary updated successfully"}

@app.get("/api/expenses")
def get_expenses():
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM expenses ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

@app.post("/api/expenses")
def create_expense(e):
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("INSERT INTO expenses (reason, amount) VALUES (?, ?)", (e.reason, e.amount))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "Expense recorded successfully"}

@app.get("/api/reports/sales")
def get_sales_report():
    conn = get_db()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 50")
    orders = cursor.fetchall()
    conn.close()
    return [dict(r) for r in orders]

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port)
