import hashlib
import json
import os
import shutil
import sqlite3
import stat
import tempfile
import uuid
import zipfile
import zlib
from contextlib import closing
from pathlib import Path, PurePosixPath

from django.apps import apps
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.db.migrations.loader import MigrationLoader


BACKUP_FORMAT = 'semester4-manager-backup'
BACKUP_VERSION = 1
MAX_BACKUP_UPLOAD_SIZE = 512 * 1024 * 1024
MAX_BACKUP_EXPANDED_SIZE = 1024 * 1024 * 1024
MAX_BACKUP_ENTRIES = 10000


def _connect_sqlite_database(database_name):
    database_name = str(database_name)
    return sqlite3.connect(
        database_name,
        uri=database_name.startswith('file:'),
    )


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _write_backup_archive(output_file):
    if connection.vendor != 'sqlite':
        raise ValidationError('Database backups are supported for SQLite databases only.')

    database_name = connection.settings_dict['NAME']
    if str(database_name) == ':memory:':
        raise ValidationError('A file-backed SQLite database is required for backups.')

    with tempfile.TemporaryDirectory() as temporary_directory:
        snapshot_path = Path(temporary_directory) / 'database.sqlite3'
        with closing(_connect_sqlite_database(database_name)) as source:
            with closing(sqlite3.connect(str(snapshot_path))) as snapshot:
                source.backup(snapshot)

        media_root = Path(settings.MEDIA_ROOT)
        media_files = []
        with zipfile.ZipFile(
            output_file, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as archive:
            archive.write(snapshot_path, 'database.sqlite3')
            if media_root.exists():
                for current_root, directories, filenames in os.walk(
                    media_root, followlinks=False
                ):
                    directories[:] = [
                        name
                        for name in directories
                        if not (Path(current_root) / name).is_symlink()
                    ]
                    for filename in filenames:
                        file_path = Path(current_root) / filename
                        if file_path.is_symlink():
                            continue
                        relative_path = file_path.relative_to(media_root).as_posix()
                        archive_name = f'media/{relative_path}'
                        digest = hashlib.sha256()
                        size = 0
                        with open(file_path, 'rb') as source_file:
                            with archive.open(archive_name, 'w') as destination:
                                for chunk in iter(
                                    lambda: source_file.read(1024 * 1024), b''
                                ):
                                    digest.update(chunk)
                                    size += len(chunk)
                                    destination.write(chunk)
                        media_files.append(
                            {
                                'path': archive_name,
                                'sha256': digest.hexdigest(),
                                'size': size,
                            }
                        )

            manifest = {
                'format': BACKUP_FORMAT,
                'version': BACKUP_VERSION,
                'application_version': getattr(settings, 'APP_VERSION', '1.0.0'),
                'database_sha256': _sha256_file(snapshot_path),
                'media_files': media_files,
            }
            archive.writestr(
                'backup.json',
                json.dumps(manifest, separators=(',', ':'), sort_keys=True),
            )


def write_backup_archive(output_file):
    _write_backup_archive(output_file)


def save_safety_backup():
    backup_directory = Path(settings.BASE_DIR) / 'backups'
    backup_directory.mkdir(parents=True, exist_ok=True)
    backup_path = backup_directory / (
        f'semester4-manager-{uuid.uuid4().hex}.zip'
    )
    temporary_path = backup_directory / f'.{backup_path.name}.tmp'
    try:
        with open(temporary_path, 'xb') as output:
            _write_backup_archive(output)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_path, backup_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
    return backup_path


def _safe_archive_name(name):
    if not name or '\\' in name or ':' in name or name.startswith('/'):
        return False
    parts = name.split('/')
    return all(part not in {'', '.', '..'} for part in parts)


def _validate_database(database_path):
    try:
        with closing(sqlite3.connect(str(database_path))) as database:
            integrity = database.execute('PRAGMA quick_check').fetchone()
            if not integrity or integrity[0] != 'ok':
                raise ValidationError('The backup database failed its integrity check.')
            if database.execute('PRAGMA foreign_key_check').fetchone():
                raise ValidationError('The backup database contains invalid relationships.')

            tables = {
                row[0]
                for row in database.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            required_models = apps.get_models(include_auto_created=True)
            for model in required_models:
                if model._meta.proxy or model._meta.swapped:
                    continue
                table = model._meta.db_table
                if table not in tables:
                    raise ValidationError(
                        f'The backup is missing required database table "{table}".'
                    )
                columns = {
                    row[1]
                    for row in database.execute(
                        f'PRAGMA table_info("{table}")'
                    )
                }
                expected_columns = {
                    field.column for field in model._meta.local_fields
                }
                if not expected_columns.issubset(columns):
                    raise ValidationError(
                        'The backup database is incompatible with this application version.'
                    )

            applied_migrations = {
                (app_label, migration_name)
                for app_label, migration_name in database.execute(
                    'SELECT app, name FROM django_migrations'
                )
            }
    except sqlite3.DatabaseError as error:
        raise ValidationError('The uploaded file is not a valid SQLite database.') from error

    required_migrations = set(MigrationLoader(None).graph.leaf_nodes())
    if not required_migrations.issubset(applied_migrations):
        raise ValidationError(
            'The backup is missing required migrations for this application version.'
        )


def validate_backup_archive(upload, staging_directory):
    if upload.size > MAX_BACKUP_UPLOAD_SIZE:
        raise ValidationError('Backup archives must be 512 MB or smaller.')
    upload.seek(0)
    try:
        archive = zipfile.ZipFile(upload)
    except zipfile.BadZipFile as error:
        raise ValidationError('Upload a valid Semester4-Manager backup ZIP.') from error

    with archive:
        entries = archive.infolist()
        if not entries or len(entries) > MAX_BACKUP_ENTRIES:
            raise ValidationError('The backup archive has an invalid number of files.')
        if sum(entry.file_size for entry in entries) > MAX_BACKUP_EXPANDED_SIZE:
            raise ValidationError('The expanded backup is larger than the 1 GB limit.')
        names = [entry.filename for entry in entries]
        if len(names) != len(set(names)):
            raise ValidationError('The backup archive contains duplicate file paths.')
        for entry in entries:
            mode = entry.external_attr >> 16
            if (
                not _safe_archive_name(entry.filename)
                or entry.is_dir()
                or stat.S_ISLNK(mode)
                or entry.flag_bits & 0x1
            ):
                raise ValidationError('The backup archive contains an unsafe file path.')

        if 'backup.json' not in names or 'database.sqlite3' not in names:
            raise ValidationError('The ZIP is missing its backup manifest or database.')
        manifest_info = archive.getinfo('backup.json')
        if manifest_info.file_size > 1024 * 1024:
            raise ValidationError('The backup manifest is too large.')
        try:
            manifest = json.loads(archive.read('backup.json'))
        except (UnicodeDecodeError, json.JSONDecodeError, zipfile.BadZipFile, zlib.error) as error:
            raise ValidationError('The backup manifest is invalid or corrupted.') from error
        if (
            not isinstance(manifest, dict)
            or manifest.get('format') != BACKUP_FORMAT
            or manifest.get('version') != BACKUP_VERSION
            or manifest.get('application_version')
            != getattr(settings, 'APP_VERSION', '1.0.0')
            or not isinstance(manifest.get('media_files'), list)
        ):
            raise ValidationError('This is not a supported Semester4-Manager backup.')

        media_manifest = manifest['media_files']
        media_paths = set()
        for media_file in media_manifest:
            if not isinstance(media_file, dict):
                raise ValidationError('The backup media manifest is invalid.')
            name = media_file.get('path')
            digest = media_file.get('sha256')
            size = media_file.get('size')
            if (
                not isinstance(name, str)
                or not name.startswith('media/')
                or not _safe_archive_name(name)
                or name in media_paths
                or not isinstance(digest, str)
                or len(digest) != 64
                or not isinstance(size, int)
                or size < 0
            ):
                raise ValidationError('The backup media manifest is invalid.')
            media_paths.add(name)
            try:
                entry = archive.getinfo(name)
            except KeyError as error:
                raise ValidationError('The backup is missing an uploaded media file.') from error
            if entry.file_size != size:
                raise ValidationError('A media file size does not match its manifest.')

        expected_names = {'backup.json', 'database.sqlite3'} | media_paths
        if set(names) != expected_names:
            raise ValidationError('The backup contains unexpected files.')

        staging_directory = Path(staging_directory)
        database_path = staging_directory / 'database.sqlite3'
        digest = hashlib.sha256()
        try:
            with archive.open('database.sqlite3') as source:
                with open(database_path, 'xb') as destination:
                    for chunk in iter(lambda: source.read(1024 * 1024), b''):
                        digest.update(chunk)
                        destination.write(chunk)
            if digest.hexdigest() != manifest.get('database_sha256'):
                raise ValidationError('The backup database checksum is invalid.')

            media_root = staging_directory / 'media'
            media_root.mkdir()
            for name in media_paths:
                relative_path = PurePosixPath(name).relative_to('media')
                target = media_root.joinpath(*relative_path.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                file_digest = hashlib.sha256()
                with archive.open(name) as source:
                    with open(target, 'xb') as destination:
                        for chunk in iter(lambda: source.read(1024 * 1024), b''):
                            file_digest.update(chunk)
                            destination.write(chunk)
                expected = next(
                    item['sha256'] for item in media_manifest if item['path'] == name
                )
                if file_digest.hexdigest() != expected:
                    raise ValidationError('An uploaded media file checksum is invalid.')
        except (zipfile.BadZipFile, RuntimeError, zlib.error) as error:
            raise ValidationError('The backup archive is corrupted or encrypted.') from error

    _validate_database(database_path)
    return database_path, media_root


def install_validated_backup(
    database_file,
    staged_media_root,
    *,
    database_path=None,
    media_root=None,
    close_connections=True,
):
    if connection.vendor != 'sqlite':
        raise ValidationError('Database restore is supported for SQLite databases only.')
    database_name = (
        connection.settings_dict['NAME']
        if database_path is None
        else database_path
    )
    database_path = Path(database_name)
    if (
        str(database_path) == ':memory:'
        or str(database_path).startswith('file:')
        and 'mode=memory' in str(database_path)
    ):
        raise ValidationError('A file-backed SQLite database is required for restore.')
    media_root = Path(settings.MEDIA_ROOT if media_root is None else media_root)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    media_root.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix='.settings-db-restore-', dir=database_path.parent
    ) as database_temp:
        prepared_database = Path(database_temp) / 'new.sqlite3'
        shutil.copyfile(database_file, prepared_database)
        previous_database = Path(database_temp) / 'previous.sqlite3'

        with tempfile.TemporaryDirectory(
            prefix='.settings-media-restore-', dir=media_root.parent
        ) as media_temp:
            prepared_media = Path(media_temp) / 'new-media'
            shutil.copytree(staged_media_root, prepared_media)
            previous_media = Path(media_temp) / 'previous-media'

            if close_connections:
                connections.close_all()
            for suffix in ('-wal', '-shm'):
                sidecar = Path(f'{database_path}{suffix}')
                if sidecar.exists():
                    raise ValidationError(
                        'SQLite still has an active journal file. Stop other application '
                        'workers and retry the restore.'
                    )

            database_moved = False
            media_moved = False
            database_installed = False
            media_installed = False
            try:
                if database_path.exists():
                    os.replace(database_path, previous_database)
                    database_moved = True
                if media_root.exists():
                    os.replace(media_root, previous_media)
                    media_moved = True
                os.replace(prepared_media, media_root)
                media_installed = True
                os.replace(prepared_database, database_path)
                database_installed = True
            except OSError:
                if database_installed and database_path.exists():
                    database_path.unlink()
                if media_installed and media_root.exists():
                    shutil.rmtree(media_root)
                if database_moved and previous_database.exists():
                    os.replace(previous_database, database_path)
                if media_moved and previous_media.exists():
                    os.replace(previous_media, media_root)
                raise
