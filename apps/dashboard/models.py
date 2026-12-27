from django.core.exceptions import ValidationError
from django.db import models


MAX_PROFILE_PICTURE_SIZE = 5 * 1024 * 1024


def validate_profile_picture(upload):
    if upload.size > MAX_PROFILE_PICTURE_SIZE:
        raise ValidationError('Profile pictures must be 5 MB or smaller.')

    extension = upload.name.rsplit('.', 1)[-1].lower() if '.' in upload.name else ''
    signatures = {
        'jpg': lambda header: header.startswith(b'\xff\xd8\xff'),
        'jpeg': lambda header: header.startswith(b'\xff\xd8\xff'),
        'png': lambda header: header.startswith(b'\x89PNG\r\n\x1a\n'),
        'webp': lambda header: (
            len(header) >= 12
            and header[:4] == b'RIFF'
            and header[8:12] == b'WEBP'
        ),
    }
    position = upload.tell()
    upload.seek(0)
    header = upload.read(12)
    upload.seek(position)
    if extension not in signatures or not signatures[extension](header):
        raise ValidationError('Upload a valid JPG, PNG, or WebP image.')


class ApplicationSettings(models.Model):
    class Theme(models.TextChoices):
        LIGHT = 'light', 'Light'
        DARK = 'dark', 'Dark'
        SYSTEM = 'system', 'System'

    class Density(models.TextChoices):
        COMFORTABLE = 'comfortable', 'Comfortable'
        COMPACT = 'compact', 'Compact'

    class FirstDayOfWeek(models.IntegerChoices):
        MONDAY = 0, 'Monday'
        TUESDAY = 1, 'Tuesday'
        WEDNESDAY = 2, 'Wednesday'
        THURSDAY = 3, 'Thursday'
        FRIDAY = 4, 'Friday'
        SATURDAY = 5, 'Saturday'
        SUNDAY = 6, 'Sunday'

    full_name = models.CharField(max_length=120, blank=True)
    profile_picture = models.FileField(
        upload_to='profile/',
        blank=True,
        validators=[validate_profile_picture],
    )
    email = models.EmailField(blank=True)
    bio = models.CharField(max_length=300, blank=True)

    theme = models.CharField(
        max_length=10, choices=Theme.choices, default=Theme.LIGHT
    )
    interface_density = models.CharField(
        max_length=12,
        choices=Density.choices,
        default=Density.COMFORTABLE,
    )

    university_name = models.CharField(max_length=160, blank=True)
    course_name = models.CharField(max_length=160, blank=True)
    current_semester = models.CharField(max_length=60, blank=True)
    academic_year = models.CharField(max_length=40, blank=True)
    semester_start_date = models.DateField(null=True, blank=True)
    semester_end_date = models.DateField(null=True, blank=True)

    date_format = models.CharField(
        max_length=5,
        choices=(('d/m/Y', 'DD/MM/YYYY'), ('m/d/Y', 'MM/DD/YYYY')),
        default='d/m/Y',
    )
    time_format = models.CharField(
        max_length=5,
        choices=(('g:i A', '12-hour'), ('H:i', '24-hour')),
        default='g:i A',
    )
    first_day_of_week = models.PositiveSmallIntegerField(
        choices=FirstDayOfWeek.choices,
        default=FirstDayOfWeek.MONDAY,
    )
    default_task_priority = models.CharField(
        max_length=10,
        choices=(('low', 'Low'), ('medium', 'Medium'), ('high', 'High')),
        default='medium',
    )
    default_task_category = models.CharField(
        max_length=12,
        choices=(
            ('academic', 'Academic'),
            ('casual', 'Casual'),
            ('other', 'Other'),
        ),
        default='other',
    )

    class Meta:
        verbose_name = 'application settings'
        verbose_name_plural = 'application settings'

    def clean(self):
        super().clean()
        if (
            self.semester_start_date
            and self.semester_end_date
            and self.semester_start_date > self.semester_end_date
        ):
            raise ValidationError(
                {'semester_end_date': 'Semester end date must be on or after its start date.'}
            )

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        instance, _ = cls.objects.get_or_create(pk=1)
        return instance

    def __str__(self):
        return 'Semester4-Manager settings'
