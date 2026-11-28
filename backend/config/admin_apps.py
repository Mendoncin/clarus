from django.contrib.admin.apps import AdminConfig


class SecurityAdminConfig(AdminConfig):
    default_site = "config.admin_site.SecurityAdminSite"
