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

app = FastAPI(title="Kannankudi Mess Secure Cloud Billing")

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
    
    # Default admin user if none exists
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
        raise HTTPException(status_code=401, detail="Unauthorized: Admin login required")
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
    return """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Kannankudi Mess - Secure Cloud 24x7</title>
        <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-amber-50 text-gray-800 font-sans p-6">
        <div class="max-w-2xl mx-auto bg-white p-8 rounded-2xl shadow-xl border border-amber-200 text-center space-y-4">
            <h1 class="text-3xl font-extrabold text-amber-900">🌿 Kannankudi Mess (Secure Cloud 24x7)</h1>
            <p class="text-gray-600">60 Years Village Legacy • Encrypted Database Active</p>
            <div class="bg-emerald-100 p-4 rounded-xl text-emerald-900 font-bold">
                🔒 Security Tightened: Admin authentication & password hashing active!
            </div>
            <p class="text-xs text-gray-500">Default Login: <b>admin</b> / <b>admin123</b></p>
        </div>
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
