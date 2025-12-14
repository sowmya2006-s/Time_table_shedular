from django.db import models

class Batch(models.Model):
    batch_id = models.IntegerField(primary_key=True)
    batch_name = models.CharField(max_length=50)
    semester = models.IntegerField()
    strength = models.IntegerField()

    def __str__(self):
        return self.batch_name

class Faculty(models.Model):
    faculty_id = models.IntegerField(primary_key=True)
    name = models.CharField(max_length=100)
    subject = models.CharField(max_length=100)
    weekly_load = models.IntegerField()
    avg_leaves_per_month = models.IntegerField()

    def __str__(self):
        return self.name

class Classroom(models.Model):
    room_id = models.IntegerField(primary_key=True)
    capacity = models.IntegerField()
    type = models.CharField(max_length=50)

    def __str__(self):
        return f"{self.type} - {self.room_id}"

class Subject(models.Model):
    subject_id = models.IntegerField(primary_key=True)
    subject_name = models.CharField(max_length=100)
    classes_per_week = models.IntegerField()

    def __str__(self):
        return self.subject_name

class SpecialClass(models.Model):
    class_id = models.IntegerField(primary_key=True)
    subject_name = models.CharField(max_length=100)
    fixed_day = models.CharField(max_length=20)
    fixed_time = models.CharField(max_length=20)

    def __str__(self):
        return f"{self.subject_name} - {self.fixed_day} {self.fixed_time}"

class GeneratedTimetable(models.Model):
    session_id = models.CharField(max_length=20)
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    room = models.ForeignKey(Classroom, on_delete=models.CASCADE)
    day = models.CharField(max_length=20)
    slot = models.CharField(max_length=20)
    faculty = models.ForeignKey(Faculty, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)  # for ordering

    class Meta:
        verbose_name = "Generated Timetable"
        verbose_name_plural = "Generated Timetables"

    def __str__(self):
        return f"{self.batch.batch_name} - {self.subject.subject_name} ({self.day} {self.slot})"
