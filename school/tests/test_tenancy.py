from django.apps import apps
from django.test import TestCase, Client
from django.urls import reverse

from school.context_processors import user_notifications
from school.models import User, School


class TenancyTests(TestCase):
    def setUp(self):
        self.client = Client()
        # Create two schools
        self.school1 = School.objects.create(name='Kwa Maingi', is_active=True)
        self.school2 = School.objects.create(name='Faith Junior', is_active=True)

        # Create admins for each school
        self.admin1 = User.objects.create_user(username='kwa_admin', password='admin1pass', role='school_admin')
        self.admin1.school = self.school1
        self.admin1.save()

        self.admin2 = User.objects.create_user(username='faith_admin', password='admin2pass', role='school_admin')
        self.admin2.school = self.school2
        self.admin2.save()

        # Create students in each school (students require admission_number, class_name, birth_certificate_number)
        self.student1 = User.objects.create_user(username='kwastudent', password='s1pass', role='student', admission_number='ADM001', class_name='Form 1A', birth_certificate_number='BC001')
        self.student1.school = self.school1
        self.student1.save()

        self.student2 = User.objects.create_user(username='faithstudent', password='s2pass', role='student', admission_number='ADM002', class_name='Form 1A', birth_certificate_number='BC002')
        self.student2.school = self.school2
        self.student2.save()

    def test_school_admin_sees_only_their_school_users(self):
        # Verify DB-level scoping: school_admin should only manage users of their school
        current_school = self.admin1.school
        users_qs = User.objects.exclude(id=self.admin1.id).filter(school=current_school)
        usernames = {u.username for u in users_qs}
        self.assertIn(self.student1.username, usernames)
        self.assertNotIn(self.student2.username, usernames)

    def test_site_admin_sees_all_users(self):
        # DB-level check: site_admin should be able to access all users (no school filter)
        site_admin = User.objects.create_user(username='siteadmin', password='sitepass', role='site_admin')
        users_qs = User.objects.exclude(id=site_admin.id)
        usernames = {u.username for u in users_qs}
        self.assertIn(self.student1.username, usernames)
        self.assertIn(self.student2.username, usernames)

    def test_logo_less_school_does_not_inherit_shared_logo(self):
        self.client.force_login(self.admin1)
        request = self.client.get('/admins/').wsgi_request
        context = user_notifications(request)
        self.assertEqual(context['school_favicon_url'], '')
