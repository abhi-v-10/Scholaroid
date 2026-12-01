import logging

from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models import F
from . import otp
from .forms import *
from .models import PendingRegistration
from django.contrib import messages
from .forms import ChangePasswordForm
from django.http import HttpResponse, JsonResponse
from studentsApp.models import Student
from teachersApp.models import Teacher
from classesApp.models import ClassRoom
from attendanceApp.models import Attendance
from examsApp.models import Exam  # removed ExamResult
from messagingApp.models import Message
from parentsApp.models import Parent  # added for parent count
from accountsApp.models import Notice  # added for notifications
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)
User = get_user_model()

def home(request):
    return render(request, 'home.html')

def register_admin(request):
    if request.method == 'POST':
        form = AdminRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'success': True, 'redirect_url': reverse('home')})
            return redirect('home')
        else:
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                errors = {f: list(v) for f, v in form.errors.items()}
                return JsonResponse({'success': False, 'field_errors': errors}, status=400)
    else:
        form = AdminRegistrationForm()
    return render(request, 'accountsApp/register.html', {'form': form})

def register_teacher(request):
    if request.method == 'POST':
        form = TeacherRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'success': True, 'redirect_url': reverse('home')})
            return redirect('home')
        else:
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                errors = {f: list(v) for f, v in form.errors.items()}
                return JsonResponse({'success': False, 'field_errors': errors}, status=400)
    else:
        form = TeacherRegistrationForm()
    return render(request, 'accountsApp/register.html', {'form': form})

PENDING_SESSION_KEY = 'pending_registration_id'


def _register_with_otp(request, form_class, role):
    """Validate the signup, email a code, and hold the data until the code is confirmed."""
    ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest'
    if request.method == 'POST':
        form = form_class(request.POST)
        if form.is_valid():
            PendingRegistration.objects.filter(created_at__lt=timezone.now() - otp.PENDING_LIFETIME).delete()
            data = form.cleaned_data
            email = data['email']
            # one live code per address, so repeated signups cannot flood an inbox
            previous = PendingRegistration.objects.filter(email__iexact=email).order_by('-sent_at').first()
            wait = otp.resend_wait_seconds(previous) if previous else 0
            if wait:
                error = f"A code was just sent. Try again in {wait} seconds."
            else:
                pending = PendingRegistration(
                    username=data['username'],
                    email=email,
                    role=role,
                    password=make_password(data['password1']),
                    parent_email=(data.get('parent_email') or '').lower(),
                )
                try:
                    otp.send_otp(pending)
                except Exception:
                    logger.exception("Could not send signup OTP")
                    error = "We could not send the verification email. Please try again later."
                else:
                    request.session[PENDING_SESSION_KEY] = pending.pk
                    if ajax:
                        return JsonResponse({'success': True, 'redirect_url': reverse('verify_otp')})
                    return redirect('verify_otp')
            form.add_error('email', error)
        if ajax:
            errors = {f: list(v) for f, v in form.errors.items()}
            return JsonResponse({'success': False, 'field_errors': errors}, status=400)
    else:
        form = form_class()
    return render(request, 'accountsApp/register.html', {'form': form, 'needs_otp': True})


def register_student(request):
    return _register_with_otp(request, StudentRegistrationForm, 'student')


def register_parent(request):
    return _register_with_otp(request, ParentRegistrationForm, 'parent')


def _create_verified_user(pending):
    # the post_save signal creates the role profile and links students to a new parent
    user = User.objects.create(
        username=pending.username, email=pending.email, role=pending.role, password=pending.password,
    )
    if pending.role == 'student' and pending.parent_email:
        Student.objects.filter(user=user).update(parent_email=pending.parent_email)
    return user


def verify_otp(request):
    pending = PendingRegistration.objects.filter(pk=request.session.get(PENDING_SESSION_KEY)).first()
    if pending is None:
        messages.error(request, "Your signup session expired. Please register again.")
        return redirect('home')

    form = OTPForm()
    if request.method == 'POST' and 'resend' in request.POST:
        wait = otp.resend_wait_seconds(pending)
        if pending.sent_count >= otp.MAX_SENDS:
            messages.error(request, "Resend limit reached. Please register again later.")
        elif wait:
            messages.error(request, f"Please wait {wait} seconds before requesting a new code.")
        else:
            try:
                otp.send_otp(pending)
                messages.success(request, "A new code has been sent.")
            except Exception:
                logger.exception("Could not resend signup OTP")
                messages.error(request, "We could not send the email. Please try again later.")
        return redirect('verify_otp')

    if request.method == 'POST':
        form = OTPForm(request.POST)
        if form.is_valid():
            # count the attempt in the database so parallel requests cannot exceed the limit
            allowed = PendingRegistration.objects.filter(
                pk=pending.pk, attempts__lt=otp.MAX_ATTEMPTS
            ).update(attempts=F('attempts') + 1)
            if not allowed:
                form.add_error('otp', "Too many wrong attempts. Request a new code.")
            elif otp.is_expired(pending):
                form.add_error('otp', "This code has expired. Request a new code.")
            elif not otp.code_matches(pending, form.cleaned_data['otp']):
                form.add_error('otp', "Incorrect code.")
            elif User.objects.filter(username__iexact=pending.username).exists():
                pending.delete()
                messages.error(request, "That username was just taken. Please register again.")
                return redirect(f'register_{pending.role}')
            else:
                with transaction.atomic():
                    user = _create_verified_user(pending)
                    pending.delete()
                del request.session[PENDING_SESSION_KEY]
                login(request, user, backend='django.contrib.auth.backends.ModelBackend')
                return redirect('home')

    return render(request, 'accountsApp/verify_otp.html', {'form': form, 'email': pending.email})

def login_user(request):
    # Handle normal and AJAX login requests. For AJAX we return JSON so the client
    # can show the success animation and delay before performing the redirect.
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            # on AJAX requests return JSON with redirect URL
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'success': True, 'redirect_url': reverse('home')})
            return redirect('home')
        else:
            # invalid credentials
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'success': False, 'errors': ['Invalid credentials.']}, status=400)
            messages.error(request, "Invalid credentials. Please try again.")
    return render(request, 'accountsApp/login.html')

@login_required
def logout_user(request):
    logout(request)
    return redirect('home')


@login_required
def dashboard_admin(request):
    if request.user.role != 'admin':
        return render(request, 'errors/403.html')

    context = {
        "student_count": Student.objects.count(),
        "teacher_count": Teacher.objects.count(),
        "parent_count": Parent.objects.count(),
        "class_count": ClassRoom.objects.count(),
        "exam_count": Exam.objects.count(),
        "notification_count": Notice.objects.count(),
        "recent_attendance": Attendance.objects.order_by('-date')[:5],
        "recent_messages": Message.objects.order_by('-timestamp')[:5],
        "recent_exams": Exam.objects.filter(exam_date__gte=timezone.now().date()).order_by('exam_date')[:5],
        "recent_students": Student.objects.order_by('-admission_date')[:5],
        "recent_notifications": Notice.objects.order_by('-created_at')[:5],
        "active_users": get_user_model().objects.filter(is_active=True).count(),
    }
    return render(request, "accountsApp/dashboard.html", context)

@login_required
def profile_view(request):
    if request.method == 'POST':
        if 'remove_photo' in request.POST:
            if request.user.profile_photo:
                request.user.profile_photo.delete(save=False)
            request.user.profile_photo = None
            request.user.save()
            messages.success(request, "Profile photo removed.")
            return redirect('profile')
        form = ProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Profile updated successfully.")
            return redirect('profile')
        else:
            messages.error(request, "Please fix the errors below.")
    else:
        form = ProfileForm(instance=request.user)

    context = {'form': form}
    context.update(_profile_overview_context(request.user))

    return render(request, 'accountsApp/profile.html', context)


def _profile_overview_context(user):
    """Builds the read-only data shown on the profile page's Overview tab."""
    overview = {}

    if user.role == 'student':
        try:
            student = Student.objects.select_related('class_room', 'parent__user').get(user=user)
            overview['student'] = student
            overview['attendance_present'] = Attendance.objects.filter(student=student, status='present').count()
            overview['attendance_absent'] = Attendance.objects.filter(student=student, status='absent').count()
            overview['attendance_late'] = Attendance.objects.filter(student=student, status='late').count()
        except Student.DoesNotExist:
            pass

    elif user.role == 'teacher':
        try:
            teacher = Teacher.objects.prefetch_related('subject', 'assigned_class').get(user=user)
            overview['teacher'] = teacher
        except Teacher.DoesNotExist:
            pass

    elif user.role == 'parent':
        try:
            parent = Parent.objects.get(user=user)
            overview['parent'] = parent
            overview['children'] = Student.objects.select_related('class_room').filter(parent=parent)
        except Parent.DoesNotExist:
            pass

    elif user.role == 'admin':
        overview['managed_counts'] = {
            'students': Student.objects.count(),
            'teachers': Teacher.objects.count(),
            'parents': Parent.objects.count(),
            'classes': ClassRoom.objects.count(),
            'notices': Notice.objects.filter(created_by=user).count(),
        }

    return overview


@login_required
def notice_list(request):
    notices = Notice.objects.order_by('-created_at')
    return render(request, "accountsApp/notice_list.html", {"notices": notices})


@login_required
def notice_create(request):
    user = request.user
    if not user.role == 'admin':  # Only admin can create
        return redirect("notice_list")

    if request.method == "POST":
        form = NoticeForm(request.POST)
        if form.is_valid():
            notice = form.save(commit=False)
            notice.created_by = request.user
            notice.save()
            return redirect("notice_list")
    else:
        form = NoticeForm()

    return render(request, "accountsApp/notice_form.html", {"form": form})


@login_required
def change_password(request):
    if request.method == 'POST':
        form = ChangePasswordForm(request.user, request.POST)
        if form.is_valid():
            new_password = form.cleaned_data['new_password1']
            request.user.set_password(new_password)
            request.user.save()
            messages.success(request, 'Your password has been changed successfully.')
            return redirect('profile')
    else:
        form = ChangePasswordForm(request.user)
    return render(request, 'accountsApp/change_password.html', {'form': form})
