from django.contrib import admin
from .models import Batch, Faculty, Classroom, Subject, SpecialClass

admin.site.register(Batch)
admin.site.register(Faculty)
admin.site.register(Classroom)
admin.site.register(Subject)
admin.site.register(SpecialClass)
