# Professional Site Admin Panel - Documentation

## Overview
A comprehensive, modern admin panel for site administrators to manage the entire school management system. Built with Django, Bootstrap 5, and Chart.js for a professional, responsive interface.

## Features

### 1. **Dashboard**
- **Real-time Statistics**: View total schools, users, revenue, and pending payments
- **Revenue Charts**: Interactive line chart showing revenue trends over the last 30 days
- **User Distribution**: Pie chart displaying the breakdown of users by role
- **Recent Activity**: Latest payments and newly registered users
- **Quick Actions**: Fast access to all major admin functions

### 2. **Schools Management**
- **Search & Filter**: Find schools by name or email
- **Status Filtering**: Filter between active and inactive schools
- **View Details**: See complete school information including contact details
- **Edit Schools**: Update school information
- **Bulk Actions**: Enable/disable schools

### 3. **Users Management**
- **Advanced Search**: Search by username, email, or full name
- **Role Filtering**: Filter by user role (Admin, Teacher, Student, Staff)
- **Status Management**: View active and inactive users
- **User Actions**:
  - View user profiles
  - Edit user information
  - Suspend/Unsuspend accounts
  - Delete users (with confirmation)

### 4. **Payments & Invoices**
- **Financial Overview**: Display total invoiced amount, collected amount, and pending balance
- **Invoice Management**: View all invoices with detailed information
- **Status Tracking**: Monitor invoice statuses (Draft, Sent, Pending, Paid, Partial)
- **Advanced Filtering**: Filter by date range and payment status
- **Collection Progress**: Visual progress bar showing collection rate
- **Financial Metrics**: Real-time financial statistics

### 5. **Reports**
- **User Statistics**: Total users breakdown by role
- **Financial Statistics**: Revenue, collections, and pending amounts
- **School Statistics**: Active vs inactive schools
- **Monthly Revenue Trend**: Line and bar charts showing revenue patterns
- **Export Options**: Export reports as CSV, PDF, Excel, or email

### 6. **System Settings**
- **School Information**: Configure school name, contact details, tagline
- **System Configuration**: Manage system-wide settings
- **Notification Preferences**: Control alert settings
- **System Info**: View system version and environment details

## Design Highlights

### Modern UI/UX
- **Professional Color Scheme**: Blue-based theme with accent colors
- **Responsive Layout**: Works seamlessly on desktop, tablet, and mobile devices
- **Smooth Animations**: Hover effects and transitions for better user experience
- **Sidebar Navigation**: Fixed, easily collapsible navigation menu

### Key Components
- **Statistics Cards**: Display key metrics with icons and trend indicators
- **Data Tables**: Clean, organized tables with sorting and pagination
- **Charts**: Interactive charts using Chart.js (Line, Bar, Doughnut)
- **Forms**: Modern form controls with validation
- **Modals & Alerts**: User-friendly confirmations and notifications

### Performance Features
- **Lazy Loading**: Charts load only when visible
- **Optimized Queries**: Database queries are optimized with select_related and prefetch_related
- **Caching**: System-wide settings are cached for performance
- **Responsive Images**: All images are optimized for different screen sizes

## URL Routes

```
/admin/                        - Admin Dashboard
/admin/schools/               - Manage Schools
/admin/users/                 - Manage Users
/admin/payments/              - Manage Payments & Invoices
/admin/reports/               - View Reports
/admin/settings/              - System Settings
```

## Access Control

- **Site Admin Only**: All admin panel pages are restricted to users with role `site_admin`
- **Authentication Required**: User must be logged in
- **Permission Checks**: Each view includes permission verification using `@user_passes_test(is_site_admin)`

## Color Scheme

```
Primary Blue: #2563eb
Primary Dark: #1e40af
Primary Light: #3b82f6
Success Green: #10b981
Danger Red: #ef4444
Warning Yellow: #f59e0b
Info Cyan: #06b6d4
```

## Responsive Design Breakpoints

- **Mobile**: < 768px (Sidebar collapses to hamburger menu)
- **Tablet**: 768px - 1024px (Adjusted layouts)
- **Desktop**: > 1024px (Full layouts)

## JavaScript Libraries Used

1. **Bootstrap 5.3**: UI Framework
2. **Chart.js 4.4**: Data visualization
3. **Font Awesome 6.4**: Icons
4. **Vanilla JavaScript**: Dynamic interactions

## Customization Guide

### Adding New Admin Pages

1. Create a view function in `admin_views.py`:
```python
@login_required
@user_passes_test(is_site_admin)
def new_admin_page(request):
    # Your view logic here
    return render(request, 'school/admin/new_page.html', context)
```

2. Add URL pattern in `school/urls.py`:
```python
path('admin/new-page/', admin_views.new_admin_page, name='admin_new_page'),
```

3. Create template extending `base.html`:
```html
{% extends "school/admin/base.html" %}
{% block title %}New Page{% endblock %}
{% block content %}
    <!-- Your content here -->
{% endblock %}
```

4. Add navigation item in `base.html` sidebar:
```html
<a href="{% url 'admin_new_page' %}" class="nav-link">
    <i class="fas fa-icon"></i>
    <span>New Page</span>
</a>
```

### Styling Custom Cards

```html
<div class="stat-card success">  <!-- primary, info, success, danger, warning -->
    <div class="stat-card-icon">
        <i class="fas fa-icon"></i>
    </div>
    <div class="stat-card-label">Label</div>
    <div class="stat-card-value">Value</div>
</div>
```

## Future Enhancements

- [ ] Real-time notifications using WebSockets
- [ ] Advanced analytics and AI-powered insights
- [ ] Bulk user import/export
- [ ] Custom report builder
- [ ] Email scheduling for invoices
- [ ] Two-factor authentication
- [ ] API rate limiting and monitoring
- [ ] Audit logs for all admin actions
- [ ] Advanced backup and recovery options
- [ ] Multi-language support

## Troubleshooting

### Dashboard not loading
- Verify PostgreSQL is running
- Check `.env` file for correct database credentials
- Run `python manage.py migrate` if tables are missing

### Charts not displaying
- Ensure Chart.js is properly loaded
- Check browser console for JavaScript errors
- Verify data is being passed from view to template

### Sidebar not collapsing on mobile
- Clear browser cache
- Check responsive viewport meta tag
- Test in different browsers

### Permissions denied
- Verify user role is `site_admin`
- Check `is_active` is set to True
- Ensure user has valid session

## Support

For issues or feature requests, contact the development team.
