"""Rutas de Impacto Arena (contracts/routes.md), montadas en `impacto-arena/`."""

from django.urls import path

from . import views

app_name = "arena_impact"

urlpatterns = [
    path("reuniones/", views.meetings, name="meetings"),
    path("reuniones/nueva/", views.meeting_edit, name="meeting_new"),
    path("reuniones/<int:pk>/", views.meeting_edit, name="meeting_edit"),
    path("reuniones/<int:pk>/estado/", views.meeting_toggle, name="meeting_toggle"),
    path("reuniones/<int:pk>/eliminar/", views.meeting_delete, name="meeting_delete"),
    path("reuniones/prompts/", views.meeting_prompts, name="meeting_prompts"),
    path("esquema/", views.scheme, name="scheme"),
    path("esquema/nuevo/", views.scheme_new, name="scheme_new"),
    path("esquema/<int:pk>/", views.scheme_edit, name="scheme_edit"),
    path("esquema/guardar/", views.scheme_save, name="scheme_save"),
    path("esquema/vista-previa/", views.scheme_preview, name="scheme_preview"),
    path("esquema/copiar/", views.scheme_copy, name="scheme_copy"),
    path("calificaciones/", views.scores, name="scores"),
    path("calificaciones/exportar/", views.scores_export, name="scores_export"),
    path("calificaciones/publicar/", views.scores_publish, name="scores_publish"),
    path("calificaciones/<int:pk>/", views.score_detail, name="score_detail"),
    path("calificaciones/<int:pk>/ajustar/", views.score_adjust, name="score_adjust"),
    path("calificaciones/<int:pk>/revisada/", views.score_reviewed, name="score_reviewed"),
    path("asistencia/", views.upload, name="upload"),
    path("asistencia/validar/", views.validate, name="validate"),
    path("asistencia/cargar/", views.create_batch, name="create_batch"),
    path("asistencia/procesar/<int:batch_id>/", views.process, name="process"),
    path("asistencia/revision/", views.review, name="review"),
    path("asistencia/revision/nombre/<int:record_id>/", views.review_name, name="review_name"),
    path("asistencia/revision/aviso/<int:item_id>/", views.review_notice, name="review_notice"),
    path("asistencia/revision/avisos/guardar/", views.review_notices_save, name="review_notices_save"),
    path("asistencia/revision/sesion/<int:session_id>/", views.review_session, name="review_session"),
    path("asistencia/revision/aviso-manual/", views.manual_notice, name="manual_notice"),
    path("matriz/", views.matrix, name="matrix"),
    path("matriz/exportar.csv", views.export, name="export"),
    path("matriz/celda/<int:user_id>/<int:session_id>/", views.cell, name="cell"),
    path("matriz/celda/<int:user_id>/<int:session_id>/ajuste/", views.override, name="override"),
    path("sugerencia/<int:user_id>/<int:period_id>/usar/", views.use_suggestion, name="use_suggestion"),
]
