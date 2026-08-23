from django.test import TestCase
from django.urls import reverse


class WelcomeFlowTests(TestCase):
    def test_root_redirects_to_welcome(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/welcome', response['Location'])

    def test_welcome_page_renders(self):
        response = self.client.get('/welcome/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'School operations, simplified for growth')
        self.assertContains(response, 'EduSMART')

    def test_register_page_renders(self):
        response = self.client.get('/register/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Create Account')
