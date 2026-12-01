from datetime import timedelta

from django.test import TestCase
from django.utils.timezone import now
from django.urls import reverse

from accountsApp.models import User
from classesApp.models import ClassRoom, Subjects
from examsApp.models import Exam
from .models import Student


class StudentDashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='student',
            password='pass',
            role='student',
        )
        self.class_room = ClassRoom.objects.create(
            name='Grade 5',
            section='A',
            capacity=30,
        )
        self.student = Student.objects.get(user=self.user)
        self.student.class_room = self.class_room
        self.student.save(update_fields=['class_room'])
        self.subject = Subjects.objects.create(subject='Mathematics')

    def test_dashboard_only_counts_current_and_future_exams(self):
        today = now().date()
        Exam.objects.create(
            class_room=self.class_room,
            subject=self.subject,
            exam_date=today - timedelta(days=1),
            max_marks=100,
        )
        Exam.objects.create(
            class_room=self.class_room,
            subject=self.subject,
            exam_date=today,
            max_marks=100,
        )
        Exam.objects.create(
            class_room=self.class_room,
            subject=self.subject,
            exam_date=today + timedelta(days=1),
            max_marks=100,
        )

        self.client.login(username='student', password='pass')
        response = self.client.get(reverse('dashboard_student'))

        self.assertEqual(response.context['stats']['upcoming_exams'], 2)
        self.assertEqual(len(response.context['exams']), 2)
        self.assertTrue(all(exam.exam_date >= today for exam in response.context['exams']))
