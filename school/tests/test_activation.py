from django.test import TestCase
from django.urls import reverse
from django.utils.text import slugify
from django.utils import timezone

from school.models import Package, ActivationCode, PendingSchoolRegistration, School, User, Subscription

# Monkeypatch Context.__copy__ to avoid test client template-context copy bug
try:
    from django.template import context as template_context

    def _safe_copy(self):
        dup = template_context.Context()
        dup.dicts = list(getattr(self, 'dicts', []))
        return dup

    template_context.Context.__copy__ = _safe_copy
except Exception:
    pass


class ActivationFlowTests(TestCase):
    def test_pending_registration_can_be_issued_and_completed(self):
        pkg = Package.objects.create(name='Pending Package', price=100, duration_days=30)
        site_admin = User.objects.create_user(username='pending_admin', password='admin-pass', role='site_admin')
        details = {
            'admin_full_name': 'Jane Applicant',
            'admin_role': 'School Administrator',
            'username': 'jane_admin',
            'admin_email': 'jane@example.com',
            'admin_phone': '+254700000000',
            'password': 'Strong-pass-123!',
            'school_name': 'Pending Academy',
            'school_type': 'Primary School',
            'school_location': 'Nairobi',
            'school_address': '1 Main Street',
            'payment_phone': '+254700000000',
            'package': pkg.id,
        }

        saved = self.client.post(reverse('save_registration_request'), data=details)
        self.assertEqual(saved.status_code, 200)
        pending = PendingSchoolRegistration.objects.get(username='jane_admin')
        self.assertTrue(pending.password_hash.startswith('pbkdf2_'))

        self.client.force_login(site_admin)
        issued = self.client.post(reverse('issue_registration_code', args=[pending.id]))
        self.assertRedirects(issued, reverse('registration_requests'))
        pending.refresh_from_db()
        self.assertIsNotNone(pending.activation_code_id)
        self.assertEqual(pending.status, 'activated')
        status = self.client.get(reverse('registration_request_status', args=[pending.id]))
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()['status'], 'activated')

        school = School.objects.get(name='Pending Academy')
        self.assertTrue(school.is_active)
        self.assertTrue(User.objects.filter(username='jane_admin', school=school).exists())
        self.assertTrue(pending.activation_code.used)

        self.client.logout()
        login_response = self.client.post(reverse('login'), data={
            'username': 'jane_admin',
            'password': 'Strong-pass-123!',
        })
        self.assertRedirects(login_response, reverse('dashboard'))

    def test_activation_creates_admin_and_links_to_school(self):
        # Create a package and activation code
        pkg = Package.objects.create(name='Test Package', price=0, duration_days=30)
        code = ActivationCode.objects.create(package=pkg)

        school_name = 'Kwa Maingi Activation Test'
        admin_password = 'secure-pass-123'

        # Monkeypatch Context.__copy__ to avoid test client template-context copy bug
        try:
            from django.template import context as template_context

            def _safe_copy(self):
                dup = template_context.Context()
                dup.dicts = list(getattr(self, 'dicts', []))
                return dup

            template_context.Context.__copy__ = _safe_copy
        except Exception:
            pass

        resp = self.client.post(reverse('activate_school'), data={
            'code': code.code,
            'school_name': school_name,
            'admin_password': admin_password,
        })

        # Activation page should render success template (200 OK)
        self.assertEqual(resp.status_code, 200)

        # School should be created and active
        school = School.objects.filter(name__iexact=school_name).first()
        self.assertIsNotNone(school)
        self.assertTrue(school.is_active)

        # Admin user username should be slugified school name (or with suffix if existed)
        expected_username = slugify(school.name) or school.name.lower().replace(' ', '_')
        admin_user = User.objects.filter(username__startswith=expected_username, role='school_admin').first()
        self.assertIsNotNone(admin_user, 'Admin user was not created')

        # Admin user must be linked to the created school
        self.assertEqual(admin_user.school_id, school.id)

        # Activation code should be marked used and linked to the school
        code.refresh_from_db()
        self.assertTrue(code.used)
        self.assertEqual(code.used_by_id, school.id)

        # A subscription should have been created for the school
        sub = Subscription.objects.filter(school=school, package=pkg).first()
        self.assertIsNotNone(sub)

    def test_distinct_schools_are_not_collapsed_by_name(self):
        pkg = Package.objects.create(name='Test Package', price=0, duration_days=30)

        first_code = ActivationCode.objects.create(package=pkg)
        second_code = ActivationCode.objects.create(package=pkg)

        first_response = self.client.post(reverse('activate_school'), data={
            'code': first_code.code,
            'school_name': 'Alpha School',
            'admin_password': 'secure-pass-123',
        })
        self.assertEqual(first_response.status_code, 200)

        second_response = self.client.post(reverse('activate_school'), data={
            'code': second_code.code,
            'school_name': 'Alpha School',
            'admin_password': 'secure-pass-456',
        })
        self.assertEqual(second_response.status_code, 200)

        schools = list(School.objects.filter(name__iexact='Alpha School').order_by('created_at'))
        self.assertEqual(len(schools), 2)
        self.assertTrue(all(school.is_active for school in schools))

        self.assertEqual(Subscription.objects.filter(school__in=schools).count(), 2)
        self.assertEqual(User.objects.filter(role='school_admin', school__in=schools).count(), 2)

    def test_duplicate_name_school_admin_login_uses_user_tenant(self):
        pkg = Package.objects.create(name='Tenant Package', price=100, duration_days=30)
        schools = [School.objects.create(name='Same Name School', is_active=True) for _ in range(2)]
        for index, school in enumerate(schools, start=1):
            Subscription.objects.create(
                school=school,
                package=pkg,
                price=pkg.price,
                start_date=timezone.now(),
                end_date=timezone.now() + timezone.timedelta(days=pkg.duration_days),
                active=True,
            )
            User.objects.create_user(
                username=f'same_name_admin_{index}',
                password=f'Strong-pass-{index}!',
                role='school_admin',
                school=school,
                is_active=True,
            )

        response = self.client.post(reverse('login'), data={
            'username': 'same_name_admin_2',
            'password': 'Strong-pass-2!',
        })
        self.assertRedirects(response, reverse('dashboard'))
        logged_in_user = User.objects.get(pk=self.client.session['_auth_user_id'])
        self.assertEqual(logged_in_user.school_id, schools[1].id)

    def test_activation_code_package_mismatch_rejected(self):
        pkg_a = Package.objects.create(name='Package A', price=0, duration_days=30)
        pkg_b = Package.objects.create(name='Package B', price=0, duration_days=30)

        # Create a school that previously had package B
        school = School.objects.create(name='Mismatch School', is_active=False)
        start = timezone.now()
        Subscription.objects.create(school=school, package=pkg_b, start_date=start, end_date=start + timezone.timedelta(days=pkg_b.duration_days))

        # Issue code for package A
        code = ActivationCode.objects.create(package=pkg_a)

        resp = self.client.post(reverse('activate_school'), data={
            'code': code.code,
            'school_id': school.id,
            'admin_password': 'pw12345',
        })

        # Response should render the form again with an error (200 OK)
        self.assertEqual(resp.status_code, 200)

        # Activation code must remain unused and school must stay inactive
        code.refresh_from_db()
        school.refresh_from_db()
        self.assertFalse(code.used)
        self.assertFalse(school.is_active)

        # No subscription for package A should have been created for this school
        self.assertFalse(Subscription.objects.filter(school=school, package=pkg_a).exists())

    def test_resubscribed_school_reactivates_all_school_accounts(self):
        pkg = Package.objects.create(name='Reactivate Package', price=0, duration_days=30)
        code = ActivationCode.objects.create(package=pkg)

        school = School.objects.create(name='Reactivated School', is_active=False)
        start = timezone.now()
        Subscription.objects.create(school=school, package=pkg, start_date=start, end_date=start + timezone.timedelta(days=pkg.duration_days))

        admin_user = User.objects.create_user(
            username='reactivate_admin',
            password='pw12345',
            role='school_admin',
            school=school,
            is_active=False,
        )
        teacher = User.objects.create_user(
            username='reactivate_teacher',
            password='pw12345',
            role='teacher',
            school=school,
            is_active=False,
        )
        student = User.objects.create_user(
            username='reactivate_student',
            password='pw12345',
            role='student',
            school=school,
            admission_number='ADM-101',
            class_name='Grade 1',
            birth_certificate_number='BC-101',
            is_active=False,
        )

        resp = self.client.post(reverse('activate_school'), data={
            'code': code.code,
            'school_id': school.id,
        })

        self.assertEqual(resp.status_code, 200)
        school.refresh_from_db()
        self.assertTrue(school.is_active)
        self.assertEqual(User.objects.filter(school=school, is_active=False).count(), 0)

    def test_suspended_school_blocks_login_for_school_accounts(self):
        school = School.objects.create(name='Suspended School', is_active=False)
        user = User.objects.create_user(
            username='suspendedstudent',
            password='pw12345',
            role='student',
            school=school,
            admission_number='ADM-100',
            class_name='Grade 1',
            birth_certificate_number='BC-100',
        )

        resp = self.client.post(reverse('login'), {
            'username': user.username,
            'password': 'pw12345',
        })

        self.assertEqual(resp.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_authenticated_user_from_suspended_school_is_forced_out(self):
        school = School.objects.create(name='Active School', is_active=True)
        user = User.objects.create_user(
            username='activeadmin',
            password='pw12345',
            role='school_admin',
            school=school,
        )

        self.client.force_login(user)
        school.is_active = False
        school.save(update_fields=['is_active'])

        resp = self.client.get(reverse('dashboard'))

        self.assertEqual(resp.status_code, 302)
        self.assertRedirects(resp, f"{reverse('login')}?blocked=1")
        self.assertNotIn('_auth_user_id', self.client.session)
