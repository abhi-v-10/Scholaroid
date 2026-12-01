import re
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.core import mail
from django.utils import timezone
from accountsApp import otp
from accountsApp.models import User, Notice, PendingRegistration
from studentsApp.models import Student
from accountsApp.forms import AdminRegistrationForm, TeacherRegistrationForm

class NoticeEmailSignalTests(TestCase):
    def setUp(self):
        # Create users of each role with emails
        self.admin = User.objects.create_user(username='admin', password='pass', role='admin', email='admin@example.com')
        self.teacher = User.objects.create_user(username='teacher', password='pass', role='teacher', email='teacher@example.com')
        self.parent = User.objects.create_user(username='parent', password='pass', role='parent', email='parent@example.com')
        self.student = User.objects.create_user(username='student', password='pass', role='student', email='student@example.com')

    def test_notice_creation_sends_emails(self):
        Notice.objects.create(title='Holiday', message='School will remain closed tomorrow', created_by=self.admin)
        self.assertEqual(len(mail.outbox), 4)
        subjects = {m.subject for m in mail.outbox}
        self.assertIn('Notice: Holiday', subjects)

    def test_notice_update_does_not_resend(self):
        n = Notice.objects.create(title='Event', message='Annual day', created_by=self.admin)
        self.assertEqual(len(mail.outbox), 4)
        mail.outbox.clear()
        n.message = 'Annual day updated details'
        n.save()  # should not trigger new emails
        self.assertEqual(len(mail.outbox), 0)


class AdminTeacherEmailValidationTests(TestCase):
    def test_admin_email_requires_dot_admin(self):
        form = AdminRegistrationForm(data={
            'username': 'admin2',
            'email': 'abhi@gmail.com',  # missing .admin
            'password1': 'ComplexPass123!',
            'password2': 'ComplexPass123!',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)
        self.assertIn('.admin', form.errors['email'][0])

    def test_admin_email_accepts_dot_admin(self):
        form = AdminRegistrationForm(data={
            'username': 'admin3',
            'email': 'abhi.admin@gmail.com',
            'password1': 'ComplexPass123!',
            'password2': 'ComplexPass123!',
        })
        self.assertTrue(form.is_valid(), msg=form.errors)
        user = form.save()
        self.assertEqual(user.role, 'admin')

    def test_teacher_email_requires_dot_teacher(self):
        form = TeacherRegistrationForm(data={
            'username': 'teacher2',
            'email': 'abhi@gmail.com',  # missing .teacher
            'password1': 'ComplexPass123!',
            'password2': 'ComplexPass123!',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)
        self.assertIn('.teacher', form.errors['email'][0])

    def test_teacher_email_accepts_dot_teacher(self):
        form = TeacherRegistrationForm(data={
            'username': 'teacher3',
            'email': 'abhi.teacher@gmail.com',
            'password1': 'ComplexPass123!',
            'password2': 'ComplexPass123!',
        })
        self.assertTrue(form.is_valid(), msg=form.errors)
        user = form.save()
        self.assertEqual(user.role, 'teacher')


class OTPSignupTests(TestCase):
    def signup(self, role='student', **extra):
        data = {
            'username': 'newbie', 'email': 'newbie@example.com',
            'password1': 'ComplexPass123!', 'password2': 'ComplexPass123!', **extra,
        }
        return self.client.post(reverse(f'register_{role}'), data)

    def code(self):
        return re.search(r'code is (\d{6})', mail.outbox[-1].body).group(1)

    def verify(self, code):
        return self.client.post(reverse('verify_otp'), {'otp': code})

    def test_account_is_created_only_after_correct_code(self):
        response = self.signup(parent_email='Mum@example.com')
        self.assertRedirects(response, reverse('verify_otp'))
        self.assertFalse(User.objects.exists())
        self.assertEqual(mail.outbox[0].to, ['newbie@example.com'])

        self.verify(self.code())
        user = User.objects.get(username='newbie')
        self.assertEqual(user.role, 'student')
        self.assertTrue(user.check_password('ComplexPass123!'))
        self.assertEqual(user.student.parent_email, 'mum@example.com')
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
        self.assertFalse(PendingRegistration.objects.exists())

    def test_parent_is_linked_to_student_after_verification(self):
        child = User.objects.create_user(username='kid', password='x', role='student')
        Student.objects.filter(user=child).update(parent_email='newbie@example.com')
        self.signup('parent')
        self.assertIsNone(Student.objects.get(user=child).parent)
        self.verify(self.code())
        self.assertEqual(Student.objects.get(user=child).parent.user.username, 'newbie')

    def test_wrong_code_creates_nothing_and_attempts_are_limited(self):
        self.signup()
        good = self.code()
        wrong = '000000' if good != '000000' else '111111'
        for _ in range(otp.MAX_ATTEMPTS):
            self.assertContains(self.verify(wrong), 'Incorrect code.')
        self.assertContains(self.verify(good), 'Too many wrong attempts')
        self.assertFalse(User.objects.exists())

    def test_expired_code_is_rejected(self):
        self.signup()
        PendingRegistration.objects.update(sent_at=timezone.now() - otp.OTP_LIFETIME - timedelta(seconds=1))
        self.assertContains(self.verify(self.code()), 'expired')
        self.assertFalse(User.objects.exists())

    def test_resend_has_cooldown(self):
        self.signup()
        self.client.post(reverse('verify_otp'), {'resend': '1'})
        self.assertEqual(len(mail.outbox), 1)
        PendingRegistration.objects.update(sent_at=timezone.now() - otp.RESEND_COOLDOWN)
        self.client.post(reverse('verify_otp'), {'resend': '1'})
        self.assertEqual(len(mail.outbox), 2)
        self.verify(self.code())
        self.assertTrue(User.objects.filter(username='newbie').exists())

    def test_mail_failure_shows_error_and_stores_nothing(self):
        with mock.patch('accountsApp.otp.send_mail', side_effect=OSError), self.assertLogs('accountsApp.views'):
            response = self.signup()
        self.assertIn('could not send', response.context['form'].errors['email'][0])
        self.assertFalse(PendingRegistration.objects.exists())

    def test_email_is_required(self):
        for role in ('admin', 'teacher', 'student', 'parent'):
            self.assertIn('email', self.signup(role, email='').context['form'].errors)

    def test_verified_email_cannot_be_changed_from_profile(self):
        user = User.objects.create_user(username='kid', password='x', role='student', email='kid@example.com')
        self.client.force_login(user)
        self.client.post(reverse('profile'), {'username': 'kid', 'email': 'other@example.com'})
        user.refresh_from_db()
        self.assertEqual(user.email, 'kid@example.com')

    def test_google_route_is_gone(self):
        self.assertEqual(self.client.get('/auth/login/google-oauth2/').status_code, 404)
