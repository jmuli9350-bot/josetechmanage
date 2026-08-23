# PostgreSQL Setup Instructions

## Local Development Setup

### Option 1: Use Local PostgreSQL

1. **Install PostgreSQL** (if not already installed)
   - Windows: Download from https://www.postgresql.org/download/windows/
   - Ensure PostgreSQL service is running

2. **Update .env with your credentials:**
   ```
   DB_PASSWORD=your_postgres_password
   DB_HOST=localhost
   DB_PORT=5432
   DB_USER=postgres
   ```

3. **Create the database:**
   ```powershell
   # Connect to PostgreSQL
   psql -U postgres
   
   # Create database
   CREATE DATABASE school_management;
   ```

4. **Run migrations:**
   ```powershell
   python manage.py migrate
   ```

### Option 2: Use Vercel PostgreSQL (Production)

1. Set up PostgreSQL in Vercel Storage
2. Add `DATABASE_URL` to your `.env` file:
   ```
   DATABASE_URL=postgresql://user:password@host:5432/school_management
   ```
3. Vercel will automatically use this connection string

## Testing Locally

After setting up PostgreSQL and updating .env:

```powershell
# Run migrations
python manage.py migrate

# Create superuser
python manage.py createsuperuser

# Start development server
python manage.py runserver
```

## Production (Vercel)

1. Add these environment variables in Vercel Project Settings:
   - `DATABASE_URL` - Your PostgreSQL connection string
   - `DEBUG=False`
   - `SECRET_KEY` - Generate with: python generate_secret_key.py
   - Other required variables from .env.example

2. Vercel runs `python manage.py migrate --noinput` during every production build. Ensure `DATABASE_URL` is available in the Vercel build environment so schema updates are applied before traffic reaches the new deployment.

## Supabase and Supavisor

Use the Supabase connection-pooling URL for the application runtime. For
Supavisor transaction pooling, set:

```env
DATABASE_URL=postgresql://...pooler.supabase.com:6543/postgres?sslmode=require
DB_POOLING=True
DB_CONN_MAX_AGE=0
REDIS_URL=redis://...                 # optional, recommended for multiple instances
CSRF_TRUSTED_ORIGINS=https://your-domain.example
```

`DB_CONN_MAX_AGE=0` lets Supavisor own connection reuse and prevents every
Vercel instance from retaining its own long-lived pool. For a direct Supabase
session-pool connection, use `DB_POOLING=False` and a moderate
`DB_CONN_MAX_AGE`, such as `60` or `600`.

## Cloudflare

Put the real domain behind Cloudflare and configure DNS, HTTPS, managed WAF,
bot protection, and rate-limit rules in the Cloudflare dashboard. Add rules
for login, expensive report generation/downloads, and bulk SMS submission.

Cloudflare should cache static assets only. Do not cache authenticated HTML,
financial responses, marks, reports, or other school-specific data.

## Pre-launch load tests

Test concurrent logins, fee dashboards, report generation/downloads, bulk SMS
requests, and simultaneous school-admin activity. Measure database connection
count, slow queries, latency, errors, and memory usage before going live.
