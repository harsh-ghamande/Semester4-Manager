from .models import ApplicationSettings


def application_preferences(request):
    return {'user_preferences': ApplicationSettings.load()}
