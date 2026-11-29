from django.conf import settings
from django.utils.crypto import constant_time_compare
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed


class StorageWebhookAuthentication(BaseAuthentication):
    def authenticate(self, request):
        token = settings.STORAGE_WEBHOOK_TOKEN
        authorization = request.headers.get("Authorization", "")

        if not token or not constant_time_compare(authorization, f"Bearer {token}"):
            raise AuthenticationFailed("Invalid storage webhook token.")

        return None, token

    def authenticate_header(self, request):
        return "Bearer"


class StorageWebhookAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = StorageWebhookAuthentication
    name = "storageWebhookToken"

    def get_security_definition(self, auto_schema):
        return {"type": "http", "scheme": "bearer"}
