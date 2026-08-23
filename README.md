# EduSMART - Django School Management System

This is a Django-based school management system that provides a smart dashboard for managing users, attendance, grades, and more.

## Project Structure

```
school_management/          # Main Django project settings
├── settings.py
├── urls.py
└── wsgi.py

school/                     # Django app
├── models.py              # User model
├── views.py               # Views for login, dashboard
├── urls.py                # App URL routing
├── admin.py               # Django admin configuration
└── management/
    └── commands/
        └── populate_users.py  # Command to populate initial users

templates/school/           # HTML templates
├── index.html            # Login page
└── dashboard.html        # Main dashboard

static/                     # Static files
├── style.css
├── Stylys.css
└── script.js

manage.py                   # Django management script
db.sqlite3                  # SQLite database
requirements.txt            # Python dependencies
```

## Setup Instructions

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 1.1 Configure local environment
Copy `.env.example` to `.env` and add your M-Pesa / SwiftWallet credentials and PostgreSQL database values:
```bash
copy .env.example .env
```

Then edit `.env` and fill in:
- `MPESA_CONSUMER_KEY`
- `MPESA_CONSUMER_SECRET`
- `MPESA_PASSKEY`
- `MPESA_CALLBACK_URL`
- `MPESA_ENV`
- `DB_NAME`
- `DB_USER`
- `DB_PASSWORD`
- `DB_HOST`
- `DB_PORT`
- `SWIFTWALLET_API_URL`
- `SWIFTWALLET_CLIENT_ID`
- `SWIFTWALLET_CLIENT_SECRET`
- `SWIFTWALLET_CALLBACK_URL`

### 2. Apply Migrations
```bash
python manage.py migrate
```

### 3. Populate Initial Users
```bash
python manage.py populate_users
```

### 4. Run Development Server
```bash
python manage.py runserver
```

The application will be available at `http://localhost:8000/`

## Demo Credentials

| Username | Password | Role |
|----------|----------|------|
| site_admin | admin123 | Site Administrator |
| school_admin | school123 | School Administrator |
| teacher_john | teacher01 | Teacher |
| student_emma | student01 | Student |
| hod_acad | hod_acad | HOD - Academics |
| accounts_clerk | accounts01 | Accounts Clerk |
| hod_sports | hod_sports | HOD - Sports |

## User Roles

- **Site Administrator**: Full system access, user management, system reports
- **School Administrator**: School-level user management, attendance, fees
- **Teacher**: Class management, attendance, grades, assignments
- **Student**: Course enrollment, grades, attendance, schedule
- **HOD - Academics**: Department overview, curriculum, teacher reports
- **HOD - Sports**: Sports events, teams, equipment inventory
- **Accounts Clerk**: Fee collection, expenses, financial reports

## Database

The system is configured to use PostgreSQL by default via environment variables.

Default connection values are:
- `DB_NAME=school_management`
- `DB_USER=postgres`
- `DB_HOST=localhost`
- `DB_PORT=5432`

Make sure PostgreSQL is installed and the target database exists before running migrations.

## Admin Panel

Access the Django admin panel at `/admin/` with any superuser credentials:
- Create a superuser: `python manage.py createsuperuser`

## Custom Authentication

The system uses a custom authentication backend that matches the original demo password-based authentication system. You can find it in `school/backends.py`.

## Main Features

- Role-based dashboard
- User management
- Dynamic sidebar navigation
- Multi-role support
- Database-backed user authentication
- Django admin integration

## Future Enhancements

- Complete module implementations (attendance, grades, fees)
- Real data models for classes, courses, grades
- API endpoints for mobile integration
- Email notifications
- Report generation
- Advanced reporting and analytics