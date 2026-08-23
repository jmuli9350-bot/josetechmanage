from io import StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from school.models import Assessment, School, StudentMark, Subject, User


class TeacherResultsCsvUploadTests(TestCase):
    def setUp(self):
        self.subject = Subject.objects.create(name='Mathematics')
        self.teacher = User.objects.create_user(
            username='teacher_csv',
            password='password123',
            role='teacher',
            teacher_subjects='Mathematics',
            first_name='Jane',
            last_name='Teacher',
        )
        self.class_name = 'Grade 7'
        self.student_1 = User.objects.create_user(
            username='student_csv_1',
            password='password123',
            role='student',
            class_name=self.class_name,
            admission_number='A001',
            first_name='Ann',
            last_name='Smith',
            birth_certificate_number='BC001',
        )
        self.student_2 = User.objects.create_user(
            username='student_csv_2',
            password='password123',
            role='student',
            class_name=self.class_name,
            admission_number='A002',
            first_name='Ben',
            last_name='Brown',
            birth_certificate_number='BC002',
        )
        self.client.login(username='teacher_csv', password='password123')

    def test_teacher_can_download_class_csv_template(self):
        response = self.client.get(
            reverse('teacher_marks'),
            {'class_name': self.class_name, 'subject_id': self.subject.id, 'assessment_type': 'Opener exam', 'download_csv': '1'}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response['Content-Type'])
        self.assertIn('attachment; filename=', response['Content-Disposition'])
        content = response.content.decode('utf-8')
        self.assertIn('admission_number,student_name,score,remarks', content)
        self.assertIn('A001', content)
        self.assertIn('Ann Smith', content)

    def test_teacher_csv_upload_updates_marks_only_for_valid_students(self):
        csv_data = StringIO(
            'admission_number,student_name,score,remarks\n'
            'A001,Ann Smith,78,Good effort\n'
            'A002,Ben Brown,88,Very good\n'
        )
        uploaded = SimpleUploadedFile('results.csv', csv_data.getvalue().encode('utf-8'), content_type='text/csv')

        response = self.client.post(
            reverse('teacher_marks'),
            {
                'class_name': self.class_name,
                'subject_id': self.subject.id,
                'assessment_type': 'Opener exam',
                'action': 'upload_csv',
                'csv_file': uploaded,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        assessment = Assessment.objects.filter(teacher=self.teacher, subject=self.subject, class_name=self.class_name).first()
        self.assertIsNotNone(assessment)
        self.assertEqual(StudentMark.objects.filter(assessment=assessment).count(), 2)
        self.assertEqual(StudentMark.objects.get(student=self.student_1, assessment=assessment).score, 78)
        self.assertEqual(StudentMark.objects.get(student=self.student_2, assessment=assessment).score, 88)

    def test_teacher_marks_recording_hub_is_available(self):
        response = self.client.get(reverse('teacher_recordmarks'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Record results')
        self.assertContains(response, 'Upload results')
        self.assertContains(response, 'View results')

    def test_teacher_recordmarks_download_mode_opens_selection_modal(self):
        response = self.client.get(reverse('teacher_recordmarks'), {'mode': 'download'})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context.get('show_download_modal'))
        self.assertContains(response, 'id="csvDownloadModal"')
        self.assertContains(response, 'Select assessment type')

    def test_teacher_view_results_mode_shows_clean_results_table(self):
        response = self.client.get(reverse('teacher_recordmarks'), {'mode': 'view'})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context.get('open_results_view'))
        self.assertContains(response, 'My recorded results')
        self.assertNotContains(response, 'Choose class and subject')

    def test_teacher_sees_only_classes_and_students_from_own_school(self):
        school_a = School.objects.create(name='School A', is_active=True)
        school_b = School.objects.create(name='School B', is_active=True)

        teacher_a = User.objects.create_user(
            username='teacher_school_a',
            password='password123',
            role='teacher',
            teacher_subjects='Mathematics',
            school=school_a,
        )
        User.objects.create_user(
            username='teacher_school_b',
            password='password123',
            role='teacher',
            teacher_subjects='Mathematics',
            school=school_b,
        )

        User.objects.create_user(
            username='school_a_student',
            password='password123',
            role='student',
            class_name='Form 1A',
            admission_number='A101',
            birth_certificate_number='BC101',
            school=school_a,
        )
        User.objects.create_user(
            username='school_b_student',
            password='password123',
            role='student',
            class_name='Form 1B',
            admission_number='B101',
            birth_certificate_number='BC102',
            school=school_b,
        )

        self.client.login(username='teacher_school_a', password='password123')
        response = self.client.get(reverse('teacher_recordmarks'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Form 1A')
        self.assertNotContains(response, 'Form 1B')
