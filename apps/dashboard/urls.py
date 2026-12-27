from django.urls import include, path

from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('settings/', views.settings_page, name='settings'),
    path(
        'settings/profile-picture/',
        views.settings_profile_picture,
        name='settings_profile_picture',
    ),
    path(
        'settings/backup/download/',
        views.settings_backup_download,
        name='settings_backup_download',
    ),
    path(
        'settings/backup/import/',
        views.settings_backup_import,
        name='settings_backup_import',
    ),
    path(
        'settings/data/export/<str:dataset>/',
        views.settings_data_export,
        name='settings_data_export',
    ),
    path(
        'settings/data/clear-completed/',
        views.settings_clear_completed,
        name='settings_clear_completed',
    ),
    path(
        'settings/data/reset/',
        views.settings_reset_data,
        name='settings_reset_data',
    ),
    path('', include('apps.academics.urls')),
]
