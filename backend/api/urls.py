from django.urls import path
from . import views

urlpatterns = [

    # Fetch data
    path('batches/', views.get_batches, name='get_batches'),
    path('faculty/', views.get_faculty, name='get_faculty'),
    path('classrooms/', views.get_classrooms, name='get_classrooms'),
    path('subjects/', views.get_subjects, name='get_subjects'),
    path('special-classes/', views.get_special_classes, name='get_special_classes'),

    # Timetable generation
    path('generate-timetable/', views.generate_timetable, name='generate_timetable'),

    # Generated timetables
    path('generated/', views.get_generated_timetables, name='get_generated_timetables'),
    path('generated/<int:pk>/', views.get_single_timetable, name='get_single_timetable'),
]

