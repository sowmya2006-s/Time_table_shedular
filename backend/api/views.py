from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status

from timetable.models import Batch, Faculty, Classroom, Subject, SpecialClass, GeneratedTimetable
from timetable.serializers import (
    BatchSerializer,
    FacultySerializer,
    ClassroomSerializer,
    SubjectSerializer,
    SpecialClassSerializer,
    GeneratedTimetableSerializer
)

# -------------------------------
# Fetch API Endpoints
# -------------------------------

@api_view(['GET'])
def get_batches(request):
    """Return all batches"""
    batches = Batch.objects.all()
    serializer = BatchSerializer(batches, many=True)
    return Response(serializer.data)


@api_view(['GET'])
def get_faculty(request):
    """Return all faculty"""
    faculty = Faculty.objects.all()
    serializer = FacultySerializer(faculty, many=True)
    return Response(serializer.data)


@api_view(['GET'])
def get_classrooms(request):
    """Return all classrooms"""
    rooms = Classroom.objects.all()
    serializer = ClassroomSerializer(rooms, many=True)
    return Response(serializer.data)


@api_view(['GET'])
def get_subjects(request):
    """Return all subjects"""
    subjects = Subject.objects.all()
    serializer = SubjectSerializer(subjects, many=True)
    return Response(serializer.data)


@api_view(['GET'])
def get_special_classes(request):
    """Return all special classes"""
    special = SpecialClass.objects.all()
    serializer = SpecialClassSerializer(special, many=True)
    return Response(serializer.data)


# -------------------------------
# Generated Timetable Endpoints
# -------------------------------

@api_view(['GET'])
def get_generated_timetables(request):
    """Return list of previously generated timetables"""
    timetables = GeneratedTimetable.objects.all().order_by('-id')
    serializer = GeneratedTimetableSerializer(timetables, many=True)
    return Response(serializer.data)


@api_view(['GET'])
def get_single_timetable(request, pk):
    """Return a single timetable by ID"""
    try:
        obj = GeneratedTimetable.objects.get(id=pk)
    except GeneratedTimetable.DoesNotExist:
        return Response(
            {"error": "Timetable not found"},
            status=status.HTTP_404_NOT_FOUND
        )

    serializer = GeneratedTimetableSerializer(obj)
    return Response(serializer.data)


# -------------------------------
# Generate Timetable (Example)
# -------------------------------
@api_view(['POST'])
def generate_timetable(request):
    """
    Placeholder endpoint for timetable generation.
    You can integrate your Optimizer logic here.
    """
    try:
        # Example: create a dummy timetable entry
        # Replace this with actual optimizer logic
        if not Batch.objects.exists() or not Subject.objects.exists() or not Classroom.objects.exists() or not Faculty.objects.exists():
            return Response({"error": "Please add Batch, Subject, Classroom, and Faculty first"}, status=status.HTTP_400_BAD_REQUEST)

        batch = Batch.objects.first()
        subject = Subject.objects.first()
        room = Classroom.objects.first()
        faculty = Faculty.objects.first()

        timetable = GeneratedTimetable.objects.create(
            session_id="S1",
            batch=batch,
            subject=subject,
            room=room,
            day="Monday",
            slot="09:00-10:00",
            faculty=faculty
        )

        serializer = GeneratedTimetableSerializer(timetable)
        return Response({"message": "Timetable generated successfully", "timetable": serializer.data}, status=status.HTTP_201_CREATED)

    except Exception as e:
        return Response({"error": "Failed to generate timetable", "details": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
