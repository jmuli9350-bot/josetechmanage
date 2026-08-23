from django.test import TestCase, Client
from django.urls import reverse
from schools.models import User

class HODAccessTests(TestCase):
    def setUp(self):
        # create users for roles
        self.hod_acad = User.objects.create_user(username='hod_acad', password='hodpass', role='hod_academics')
        self.hod_sports = User.objects.create_user(username='hod_sport', password='hodsport', role='hod_sports')
        self.hod_counsel = User.objects.create_user(username='hod_guid', password='hodguid', role='hod_counselling')
        self.site_admin = User.objects.create_user(username='siteadmin', password='adminpass', role='site_admin')
        self.client = Client()

    def test_root_page_is_welcome_page(self):
        resp = self.client.get('/')
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'school/welcome.html')

        login_resp = self.client.get('/login/')
        self.assertEqual(login_resp.status_code, 200)
        self.assertTemplateUsed(login_resp, 'school/index.html')

    def test_hod_login_redirects(self):
        # HOD academics
        resp = self.client.post(reverse('login'), {'username': 'hod_acad', 'password': 'hodpass'})
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse('hod_careers'), resp['Location'])

        # HOD sports
        resp = self.client.post(reverse('login'), {'username': 'hod_sport', 'password': 'hodsport'})
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse('hod_games'), resp['Location'])

        # HOD counselling
        resp = self.client.post(reverse('login'), {'username': 'hod_guid', 'password': 'hodguid'})
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse('hod_guidance'), resp['Location'])

    def test_hod_cannot_access_admin_dashboard(self):
        self.client.login(username='hod_acad', password='hodpass')
        resp = self.client.get(reverse('dashboard'))
        # should redirect away from admin dashboard
        self.assertNotEqual(resp.status_code, 200)
        self.assertIn('/', resp['Location'])

    def test_admin_can_access_admin_dashboard(self):
        self.client.login(username='siteadmin', password='adminpass')
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
