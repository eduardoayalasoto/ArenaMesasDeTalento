"""Rutas de Impacto Arena (contracts/routes.md), montadas en `impacto-arena/`."""

from django.urls import path

from . import views

app_name = "arena_impact"

urlpatterns = [
    path("asistencia/", views.upload, name="upload"),
    path("asistencia/validar/", views.validate, name="validate"),
    path("asistencia/cargar/", views.create_batch, name="create_batch"),
    path("asistencia/procesar/<int:batch_id>/", views.process, name="process"),
    path("asistencia/revision/", views.review, name="review"),
    path("asistencia/revision/nombre/<int:record_id>/", views.review_name, name="review_name"),
    path("asistencia/revision/aviso/<int:item_id>/", views.review_notice, name="review_notice"),
    path("asistencia/revision/sesion/<int:session_id>/", views.review_session, name="review_session"),
    path("asistencia/revision/aviso-manual/", views.manual_notice, name="manual_notice"),
    path("matriz/", views.matrix, name="matrix"),
    path("matriz/exportar.csv", views.export, name="export"),
    path("matriz/celda/<int:user_id>/<int:session_id>/", views.cell, name="cell"),
    path("matriz/celda/<int:user_id>/<int:session_id>/ajuste/", views.override, name="override"),
    path("parametros/", views.parameters, name="parameters"),
    path("parametros/vista-previa/", views.parameters_preview, name="parameters_preview"),
    path("sugerencia/<int:user_id>/<int:period_id>/usar/", views.use_suggestion, name="use_suggestion"),
]
