from django.apps import apps
from django.test import TestCase, Client
from django.urls import reverse

from school.models import (
    Assessment,
    School,
    StudentBalance,
    Subject,
    User,
)


class SchoolDeletionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.site_admin = User.objects.create_user(
            username='siteadmin',
            password='adminpass',
            role='site_admin',
            is_active=True
        )

    def test_deleted_school_remove_site_admin_mirror(self):
        school = School.objects.create(
            name='Delete Me School',
            address='1 Test Road',
            phone='0712345678',
            email='delete-me@example.com',
            is_active=True,
        )

        SiteAdminSchool = apps.get_model('site_admin', 'School')
        mirror = SiteAdminSchool.objects.create(
            name=school.name,
            email=school.email,
            phone=school.phone,
            address=school.address,
            city='Nairobi',
            state='Nairobi',
            country='Kenya',
            plan='free',
            is_active=True,
            subdomain='delete-me-school',
        )

        school.delete()

        self.assertFalse(School.objects.filter(id=school.id).exists())
        self.assertFalse(SiteAdminSchool.objects.filter(id=mirror.id).exists())

    def test_school_delete_deletes_only_users_in_that_school(self):
        school = School.objects.create(
            name='School With User',
            address='3 School Road',
            phone='0733333333',
            email='with-user@example.com',
            is_active=True,
        )
        other_school = School.objects.create(
            name='Other School',
            address='4 Other Road',
            phone='0744444444',
            email='other@example.com',
            is_active=True,
        )
        user = User.objects.create_user(
            username='schooladmin_user',
            password='adminpass',
            role='school_admin',
            school=school,
            is_active=True,
        )
        other_user = User.objects.create_user(
            username='other_school_user',
            password='adminpass',
            role='teacher',
            school=other_school,
            is_active=True,
        )

        school.delete()

        self.assertFalse(School.objects.filter(id=school.id).exists())
        self.assertFalse(User.objects.filter(id=user.id).exists())
        self.assertTrue(User.objects.filter(id=other_user.id).exists())

    def test_deleted_school_not_visible_in_superadmin_school_list(self):
        school1 = School.objects.create(
            name='Hidden School',
            address='1 Hidden Road',
            phone='0711111111',
            email='hidden@example.com',
            is_active=True,
        )
        school2 = School.objects.create(
            name='Visible School',
            address='2 Visible Road',
            phone='0722222222',
            email='visible@example.com',
            is_active=True,
        )

        self.client.force_login(self.site_admin)
        school1.delete()

        response = self.client.get(reverse('admin_panel_school_list'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, school1.name)
        self.assertContains(response, school2.name)

    def test_site_admin_cannot_delete_school_admin_hod_or_clerk(self):
        school = School.objects.create(
            name='Protected Roles School',
            address='5 Prevent Road',
            phone='0755555555',
            email='protected@example.com',
            is_active=True,
        )

        school_admin = User.objects.create_user(
            username='schooladmin',
            password='adminpass',
            role='school_admin',
            school=school,
            is_active=True,
        )
        hod = User.objects.create_user(
            username='hod_protect',
            password='hodpass',
            role='hod_academics',
            school=school,
            department='Academics',
            is_active=True,
        )
        clerk = User.objects.create_user(
            username='clerk_protect',
            password='clerkpass',
            role='accounts_clerk',
            school=school,
            department='Accounts',
            is_active=True,
        )

        self.client.force_login(self.site_admin)
        response = self.client.post(reverse('admin_delete_user', args=[school_admin.id]), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(User.objects.filter(id=school_admin.id).exists())

        response = self.client.post(reverse('admin_delete_user', args=[hod.id]), follow=True)
        self.assertTrue(User.objects.filter(id=hod.id).exists())

        response = self.client.post(reverse('admin_delete_user', args=[clerk.id]), follow=True)
        self.assertTrue(User.objects.filter(id=clerk.id).exists())

    def test_deleting_student_removes_student_records_but_keeps_clerk(self):
        school = School.objects.create(
            name='Student Delete School',
            address='6 Student Road',
            phone='0766666666',
            email='student-delete@example.com',
            is_active=True,
        )
        clerk = User.objects.create_user(
            username='clerk_keep',
            password='clerkpass',
            role='accounts_clerk',
            school=school,
            department='Accounts',
            is_active=True,
        )
        student = User.objects.create_user(
            username='delete_student',
            password='studentpass',
            role='student',
            school=school,
            class_name='Grade 1',
            admission_number='STD-1001',
            birth_certificate_number='BC-1001',
            is_active=True,
        )
        StudentBalance.objects.create(student=student, amount_due=5000)

        self.client.force_login(self.site_admin)
        self.client.post(reverse('admin_delete_user', args=[student.id]))

        self.assertFalse(User.objects.filter(id=student.id).exists())
        self.assertTrue(User.objects.filter(id=clerk.id).exists())
        self.assertFalse(User.objects.filter(role='student', school=school, class_name='Grade 1').exists())

    def test_delete_teacher_preserves_assessment_records(self):
        school = School.objects.create(
            name='Teacher Delete School',
            address='7 Teacher Road',
            phone='0777777777',
            email='teacher-delete@example.com',
            is_active=True,
        )
        subject = Subject.objects.create(name='Mathematics')
        teacher = User.objects.create_user(
            username='teacher_delete',
            password='teacherpass',
            role='teacher',
            school=school,
            department='Academics',
            teacher_subjects='Mathematics',
            is_active=True,
        )
        assessment = Assessment.objects.create(
            teacher=teacher,
            subject=subject,
            class_name='Grade 8',
            title='Midterm Test',
            status='submitted',
        )

        self.client.force_login(self.site_admin)
        self.client.post(reverse('admin_delete_user', args=[teacher.id]))

        assessment.refresh_from_db()
        self.assertTrue(Assessment.objects.filter(id=assessment.id).exists())
        self.assertFalse(User.objects.filter(id=teacher.id).exists())
        self.assertTrue(Assessment.objects.filter(id=assessment.id, teacher__isnull=False).exists())
