from rest_framework.decorators import api_view
from rest_framework.response import Response
from timetable.models import Batch, Faculty, Classroom, Subject, SpecialClass
from timetable.serializers import BatchSerializer, FacultySerializer, ClassroomSerializer, SubjectSerializer, SpecialClassSerializer

# API to get all batches
@api_view(['GET'])
def get_batches(request):
    batches = Batch.objects.all()
    serializer = BatchSerializer(batches, many=True)
    return Response(serializer.data)

# API to get all faculty
@api_view(['GET'])
def get_faculty(request):
    faculty = Faculty.objects.all()
    serializer = FacultySerializer(faculty, many=True)
    return Response(serializer.data)

# API to get all classrooms
@api_view(['GET'])
def get_classrooms(request):
    rooms = Classroom.objects.all()
    serializer = ClassroomSerializer(rooms, many=True)
    return Response(serializer.data)

# API to get all subjects
@api_view(['GET'])
def get_subjects(request):
    subjects = Subject.objects.all()
    serializer = SubjectSerializer(subjects, many=True)
    return Response(serializer.data)

# API to get all special classes
@api_view(['GET'])
def get_special_classes(request):
    special_classes = SpecialClass.objects.all()
    serializer = SpecialClassSerializer(special_classes, many=True)
    return Response(serializer.data)
