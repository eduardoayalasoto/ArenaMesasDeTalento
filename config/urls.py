from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.arena_impact import views as arena_impact_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.dashboards.urls")),
    path("cuenta/", include("apps.accounts.urls")),
    path("catalogo/perfiles/", include("apps.access.urls")),
    path("catalogo/", include("apps.catalog.urls")),
    path("cuestionarios/", include("apps.questionnaires.urls")),
    path("evaluaciones/", include("apps.evaluations.urls")),
    path("arena-learn/", include("apps.learning.urls")),
    path("impacto-arena/", include("apps.arena_impact.urls")),
    path("configuracion/", arena_impact_views.settings_page, name="app_settings"),
    path("configuracion/ia/", arena_impact_views.settings_ai, name="app_settings_ai"),
    path("configuracion/ia/quitar/", arena_impact_views.settings_ai_clear, name="app_settings_ai_clear"),
    path("configuracion/vista-previa/", arena_impact_views.settings_preview, name="app_settings_preview"),
]

# Servir archivos subidos (fotos) en desarrollo. En producción usar Blob/S3.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# Páginas de error personalizadas en español (se usan cuando DEBUG=False).
handler403 = "apps.core.views.error_403"
handler404 = "apps.core.views.error_404"
handler500 = "apps.core.views.error_500"
