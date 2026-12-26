# RentIt — Peer-to-Peer Rental Marketplace

A full-stack, **server-rendered** peer-to-peer rental marketplace built with **FastAPI**, **SQLAlchemy ORM**, **Alembic**, **Jinja2**, **HTML5**, and **CSS3** — strictly **zero JavaScript, zero JWT, zero AJAX/Fetch, and zero pagination**.

> **Core idea:** RentIt coordinates product listings, date-based rental requests, owner approvals, handovers, and returns. It does **not** process online payments, deposits, or wallets.

---

## Features & Modules

1. **Authentication & Server-Side Sessions**: Registration (Renter/Owner), login, logout, bcrypt password hashing, opaque server-side sessions (`user_sessions` table), session ID rotation on login, HttpOnly/SameSite cookies, and CSRF protection on every state-changing POST form.
2. **Product Listing Management (Owner)**: Create, edit, deactivate, and reactivate owned listings with strict ownership authorization and server-side image validation (extension, MIME type, binary Pillow verification, file size cap, UUID filename, path traversal guard).
3. **Listing Discovery (Public / Renter)**: Browse active approved listings using standard GET search & filter forms (keyword, category, location, price range, availability, sort) backed by parameterized SQLAlchemy queries.
4. **Booking Requests & Pricing**: Date selection with **Exclusive End-Date Policy** (`existing.start_date < requested.end_date AND existing.end_date > requested.start_date`), server-side duration & total calculation, self-rental prevention, and interactive GET price preview without JavaScript.
5. **Transactional Overlap Prevention & Lifecycle**: Multiple pending requests are allowed; approving a request re-checks confirmed bookings (`approved`, `handed_over`) inside a safe database transaction. Strict backend transitions enforce `Pending → Approved → Handed Over → Returned` (or `Pending → Rejected`) with full `BookingEvent` audit history.
6. **Admin Oversight Console**: Platform KPIs, user account activation/deactivation, listing moderation (approve/flag/remove), and read-only booking oversight.
7. **Saved Items**: Authenticated users can save active listings to a personal wishlist, revisit them from the navigation, and remove them with CSRF-protected requests.
8. **Rental Help**: A keyboard-accessible, no-JavaScript FAQ explains requests, date-based pricing, payment boundaries, owner contact, and booking overlap rules.

---

## Architecture & Diagrams

### Three-Tier Architecture

```mermaid
flowchart TB
    subgraph P["Presentation Tier (Browser)"]
        UI["HTML5 + CSS3 + Jinja2 Pages (Zero JS)"]
        Forms["GET Search Forms · CSRF POST Forms"]
    end

    subgraph A["Application Tier (FastAPI)"]
        Routers["Routers: auth · listings · wishlist · owner · renter · admin"]
        Services["Services: auth · listing · wishlist · availability · booking · upload · admin"]
        Security["Server-Side Sessions · CSRF · bcrypt · RBAC"]
    end

    subgraph D["Data Tier (Relational DB)"]
        ORM["SQLAlchemy 2.x ORM + Alembic Migrations"]
        DB["SQLite (dev) / PostgreSQL / MySQL (prod)"]
    end

    UI <-->|HTTP GET / POST| Routers
    Forms -->|GET Query / POST Form| Routers
    Routers --> Services
    Services --> Security
    Services <-->|Parameterized Queries| ORM
    ORM <--> DB
```

### Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    USER ||--o| OWNER_PROFILE : "has (owner)"
    USER ||--o| RENTER_PROFILE : "has (renter)"
    USER ||--o{ USER_SESSION : "holds"
    USER ||--o{ LISTING : "owns"
    USER ||--o{ BOOKING : "requests"
    LISTING ||--o{ BOOKING : "receives"
    BOOKING ||--o{ BOOKING_EVENT : "logs"
    USER ||--o{ BOOKING_EVENT : "triggers"

    USER {
        int id PK
        string full_name
        string email UK
        string password_hash
        string role "owner | renter | admin"
        bool is_active
        datetime created_at
    }
    OWNER_PROFILE {
        int id PK
        int user_id FK, UK
        string business_name
        string contact_details
        string address
        string verification_status
    }
    RENTER_PROFILE {
        int id PK
        int user_id FK, UK
        string contact_details
        string address
        string preferred_category
    }
    LISTING {
        int id PK
        int owner_id FK
        string name
        text description
        string category
        string location
        string condition
        string image_path
        decimal rental_rate
        string rate_unit "day | week"
        int quantity
        bool is_active
        string moderation_status
    }
    BOOKING {
        int id PK
        int listing_id FK
        int renter_id FK
        date start_date
        date end_date
        int rental_duration
        decimal unit_rate_snapshot
        decimal total_price
        string status "pending | approved | rejected | handed_over | returned"
        datetime requested_at
    }
    BOOKING_EVENT {
        int id PK
        int booking_id FK
        string event_type
        int changed_by FK
        text notes
        datetime event_at
    }
```

### Core Rental Lifecycle Flow

```mermaid
flowchart LR
    A["Owner Creates Listing"] --> B["Listing Active"]
    B --> C["Renter Searches & Selects Dates"]
    C --> D{"Server Validation"}
    D -->|Invalid / Self-Rent / Conflict| C
    D -->|Valid| E["Pending Request"]
    E --> F{"Owner Reviews (TX Re-check)"}
    F -->|Reject| G["Rejected (Closed)"]
    F -->|Approve| H["Approved (Dates Reserved)"]
    H --> I["Handed Over"]
    I --> J["Returned (Completed)"]
```

---

## Setup, Migration & Run Instructions

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure environment:**
   ```bash
   cp .env.example .env
   ```
   Set a strong `SECRET_KEY` and set `SESSION_COOKIE_SECURE=true` in HTTPS production deployments.

3. **Run Alembic database migrations:**
   ```bash
   alembic upgrade head
   ```

4. **Seed demo accounts & listings:**
   ```bash
   python -m app.seed
   ```

5. **Start the application:**
   ```bash
   uvicorn app.main:app --reload
   ```
   Open http://127.0.0.1:8000 in your browser.

---

## Demo Accounts (Local Evaluation)

| Role | Email | Password |
| :--- | :--- | :--- |
| **Owner** | `owner@rentit.local` | `Owner@12345` |
| **Owner 2** | `meera@rentit.local` | `Owner@12345` |
| **Renter** | `renter@rentit.local` | `Renter@12345` |
| **Renter 2** | `priya@rentit.local` | `Renter@12345` |
| **Admin** | `admin@rentit.local` | `Admin@12345` |

---

## Running Automated Tests

```bash
pytest -v
```

Test coverage includes:
- Registration, login, logout, session security, admin self-registration block
- CSRF token enforcement on all mutating POST routes
- Role-based access control and ownership authorization (preventing cross-owner edits & cross-renter booking access)
- Listing CRUD, deactivation hiding, and GET search/filter queries
- Image upload validation (extension, MIME, magic bytes, file size cap)
- Booking date validation, server-side price calculation (tamper resistance), self-rental block
- Transactional overlap prevention, exclusive end-date adjacent bookings, and strict `Pending → Approved → Handed Over → Returned` transitions
- Admin user activation/deactivation and listing moderation

---

## Security Highlights

- **Zero JavaScript Policy:** Enforced both in templates and via HTTP header `Content-Security-Policy: script-src 'none'`.
- **Password Hashing:** `bcrypt` (12 rounds).
- **CSRF Protection:** Constant-time `hmac.compare_digest` verification against session-bound tokens.
- **SQL Injection Defense:** 100% SQLAlchemy ORM parameterized queries.
- **Privacy:** Password hashes are never sent to templates; contact details are revealed only after booking approval.
- **Upload Safety:** Extension allowlist + MIME check + Pillow binary verification + UUID renaming + resolved directory check.
- **secure operation:** Allows only the secure connections