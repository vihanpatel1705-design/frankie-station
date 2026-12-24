# Frankie Station — POS & Stock Manager (Django + Python + Firebase Auth)

Complete **Django + Python** web application for **Frankie Station POS & Stock Manager**, secured with **Firebase Authentication** (Email/Password + Google Sign-In), server-side token verification with `firebase-admin` (including revocation checks), staff email verification + Admin approval workflow, and **Admin / Cashier** role-based access control.

---

## Features
- **Firebase Authentication & Approval Flow**:
  - `/login/`: Email/Password, show/hide password toggle, Forgot Password reset link, and Continue with Google.
  - `/signup/`: Full Name, Email, Password, Confirm Password, and Continue with Google.
  - **Instant Verified Access (No Approval Wait)**: New accounts sign in immediately after Google Sign-In or email verification (`is_approved=True`); the very first verified user receives `Admin` access automatically if no Admin exists yet. Admins can still suspend accounts or switch roles (`Admin` / `Cashier`) in Django Admin.
  - **Role-Based Access Control (RBAC)**:
    - **Cashier**: Create orders, track orders, mark orders ready, and view order history & receipts.
    - **Admin**: Full POS access plus cancel/refund orders, manage Frankie varieties, BOM recipes, stock inventory/wastage/restock, CSV export, and reset demo data.
- **POS & Orders**: Live counter billing, search & category filters (`All`, `Veg`, `Paneer & Cheese`, `Special`), live `Can make` capacity checks, Takeaway/Dine-In toggle, 5% GST calculation, Kitchen Queue (`Track` + `Mark Ready`), and printable receipts.
- **Sales Report & Excel Export**: Placed right below Order History & Logs (accessible to Cashiers & Admins) with Frankie Name, Price, Customer Name, Date Search Bar (`Today`, `Weekly`, `Monthly`, `Yearly`, `All Dates`, `Individual Date`, `From/To` range, and text search), and `Download Excel (.xlsx)` with a **TOTAL SALE** summary row at the end.
- **Dashboard**: Real-time revenue, order count, bestseller Frankie, stock health alerts, and live Frankie preparation capacity bars.
- **Frankie Varieties & Stock Inventory**: Menu CRUD with searchable ingredient dropdown and image upload/URL, raw-material stock adjustments (`+ Add`, `- Waste`, `Count`), `Low / Out of Stock` filter, and `Vendor Restock List`.
- **Frankie Recipes (BOM) & Live Order Tracker**: Exact per-Frankie ingredient quantities, cost & margin calculations, and a 5-step interactive fulfillment tracker synced with Kitchen Queue and Order History.

---

## Step-by-Step Firebase Console Setup

1. **Create a Firebase Project**
   - Open the [Firebase Console](https://console.firebase.google.com/) and click **Add project** (e.g. `frankie-station-pos`).
2. **Enable Sign-in Providers**
   - Go to **Build → Authentication → Get started**.
   - Under the **Sign-in method** tab:
     - Enable **Email/Password** (Email/Password toggle on) and click **Save**.
     - Enable **Google**, pick a project support email, and click **Save**.
   - Under **Authentication → Settings → Authorized domains**, ensure `localhost` and `127.0.0.1` are listed.
3. **Register a Web App & Copy Web Config**
   - Click the gear icon (**Project settings**) → **Your apps** → **Web (`</>`)**.
   - Register the app (e.g. `Frankie Station Web`).
   - Copy the `firebaseConfig` values (`apiKey`, `authDomain`, `projectId`, `storageBucket`, `messagingSenderId`, `appId`) for your `.env` file.
4. **Generate a Service Account Key (Admin SDK)**
   - In **Project settings → Service accounts**, click **Generate new private key** → **Generate key**.
   - Save the downloaded JSON file inside a local folder such as `secrets/firebase-service-account.json` inside `frankie_station_project/`.
   - **Never commit** `.env` or the service account JSON file (both are already ignored in `.gitignore`).

---

## Local Setup & Run Instructions

1. **Install Dependencies**
   ```bash
   cd frankie_station_project
   pip install -r requirements.txt
   ```

2. **Create `.env` from `.env.example`**
   - Copy `.env.example` to `.env`:
     ```bash
     cp .env.example .env
     ```
     *(On Windows PowerShell: `Copy-Item .env.example .env`)*
   - Fill in your Firebase Web App config (`FIREBASE_API_KEY`, `FIREBASE_AUTH_DOMAIN`, `FIREBASE_PROJECT_ID`, `FIREBASE_STORAGE_BUCKET`, `FIREBASE_MESSAGING_SENDER_ID`, `FIREBASE_APP_ID`) and `FIREBASE_SERVICE_ACCOUNT_PATH=secrets/firebase-service-account.json`.

3. **Run Migrations & Seed Demo Data**
   ```bash
   python manage.py migrate
   python manage.py seed_demo
   ```

4. **First Admin & Staff Accounts**
   - The **very first user** who signs in with Google (or verified email) on `/login/` automatically receives **`Admin`** access with **zero waiting-for-approval step**.
   - *(Optional)* To also access Django's `/admin/` database panel, create a superuser or run:
     ```bash
     python manage.py createsuperuser
     # Or link a Firebase Auth UID directly as a superuser Admin:
     python manage.py create_firebase_admin <FIREBASE_UID> <EMAIL> --name="Station Owner"
     ```
     In `/admin/` under **POS → Staff Profiles**, an Admin can change any user's **Role (`Admin` / `Cashier`)** or uncheck **Is approved** to disable access.

5. **Run the Server**
   ```bash
   python manage.py runserver
   ```
   - Open `http://127.0.0.1:8000/` (unauthenticated visits redirect to `http://127.0.0.1:8000/login/`).
   - Open `http://127.0.0.1:8000/admin/` to approve pending staff accounts and assign `Admin` or `Cashier` roles.

6. **Run Automated Tests**
   ```bash
   python manage.py test -v 2
   ```
