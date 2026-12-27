from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import NoteDocument


@receiver(post_delete, sender=NoteDocument)
def delete_note_file(sender, instance, **kwargs):
    if instance.file:
        file_name = instance.file.name
        storage = instance.file.storage
        transaction.on_commit(lambda: storage.delete(file_name))
