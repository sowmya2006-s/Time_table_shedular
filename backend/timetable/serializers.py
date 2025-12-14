from rest_framework import serializers
from .models import Batch, Faculty, Classroom, Subject, SpecialClass, GeneratedTimetable

# -------------------------------
# Batch Serializer
# -------------------------------
class BatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Batch
        fields = '__all__'

# -------------------------------
# Faculty Serializer
# -------------------------------
class FacultySerializer(serializers.ModelSerializer):
    class Meta:
        model = Faculty
        fields = '__all__'

# -------------------------------
# Classroom Serializer
# -------------------------------
class ClassroomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Classroom
        fields = '__all__'

# -------------------------------
# Subject Serializer
# -------------------------------
class SubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subject
        fields = '__all__'

# -------------------------------
# SpecialClass Serializer
# -------------------------------
class SpecialClassSerializer(serializers.ModelSerializer):
    class Meta:
        model = SpecialClass
        fields = '__all__'

# -------------------------------
# GeneratedTimetable Serializer
# -------------------------------
class GeneratedTimetableSerializer(serializers.ModelSerializer):
    batch = BatchSerializer(read_only=True)
    subject = SubjectSerializer(read_only=True)
    room = ClassroomSerializer(read_only=True)
    faculty = FacultySerializer(read_only=True)

    class Meta:
        model = GeneratedTimetable
        fields = '__all__'
