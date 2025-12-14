from django.urls import path
from .views import get_batches, get_faculty, get_classrooms, get_subjects, get_special_classes

urlpatterns = [
    path('batches/', get_batches, name='get-batches'),
    path('faculty/', get_faculty, name='get-faculty'),
    path('classrooms/', get_classrooms, name='get-classrooms'),
    path('subjects/', get_subjects, name='get-subjects'),
    path('special-classes/', get_special_classes, name='get-special-classes'),
]
