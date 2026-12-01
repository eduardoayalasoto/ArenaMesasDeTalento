"""Campo de comentarios opcional por pregunta: interruptor en el editor y captura al evaluar."""

import json

import pytest
from django.urls import reverse

from apps.core.services import questionnaire_editor as editor
from apps.core.tests.conftest import make_learn_user
from apps.core.tests.test_scoring_weighted import build_template, evaluation_with
from apps.evaluations.models import OwnershipAnswer
from apps.questionnaires.models import Question


@pytest.fixture
def talento(db):
    return make_learn_user("t.comentarios@arena-analytics.com", role="TALENTO")


def test_new_questions_default_to_comments_off(ownership_template):
    assert not Question.objects.filter(section__template=ownership_template, allow_comment=True).exists()


def test_editor_toggles_comment_switch_and_ignores_it_when_not_sent(client, talento, ownership_template):
    q = Question.objects.filter(section__template=ownership_template).first()
    client.force_login(talento)
    url = reverse("questionnaires:template_edit", args=[ownership_template.pk])
    base = {"action": "save_question", "question": q.pk, "title": q.title, "weighting_fields": "1",
            "category": q.category_id, "is_weighted": "on"}

    client.post(url, {**base, "comment_fields": "1", "allow_comment": "on"})
    q.refresh_from_db()
    assert q.allow_comment

    # Un guardado que no trae el interruptor no lo apaga.
    client.post(url, base)
    q.refresh_from_db()
    assert q.allow_comment

    # Con la marca y sin el checkbox = apagado.
    client.post(url, {**base, "comment_fields": "1"})
    q.refresh_from_db()
    assert not q.allow_comment


def test_new_version_copies_the_switch(ownership_template):
    q = Question.objects.filter(section__template=ownership_template).first()
    q.allow_comment = True
    q.save()
    copy = editor.duplicate_as_new_version(ownership_template)
    assert Question.objects.filter(section__template=copy, allow_comment=True).count() == 1


def test_comment_is_saved_without_touching_the_grade(client, collaborator, project_finite, period, area, level_jr):
    type(collaborator).objects.filter(pk=collaborator.pk).update(photo_data=b"x", photo_mime="image/jpeg")
    template, questions = build_template(area, level_jr, [("general", "General", "100.0", [None, None])])
    evaluation = evaluation_with(collaborator, project_finite, period, template, questions, [3, 4])
    client.force_login(collaborator)
    url = reverse("evaluations:ownership_autosave", args=[evaluation.pk])
    post = lambda body: client.post(url, json.dumps(body), content_type="application/json")  # noqa: E731

    # Sin el interruptor, la pregunta no admite comentarios.
    assert post({"question": questions[0].pk, "comment": "hola"}).status_code == 400

    questions[0].allow_comment = True
    questions[0].save()
    assert post({"question": questions[0].pk, "comment": "  Buen trabajo  "}).json()["ok"]
    answer = OwnershipAnswer.objects.get(evaluation=evaluation, question=questions[0])
    assert (answer.comment, answer.value) == ("Buen trabajo", 3)

    # El campo aparece en la pantalla de captura, con el texto guardado.
    html = client.get(reverse("evaluations:ownership_edit", args=[evaluation.pk])).content.decode()
    assert f'id="comment-{questions[0].pk}"' in html and "Buen trabajo" in html
    assert f'id="comment-{questions[1].pk}"' not in html


@pytest.mark.django_db
def test_consultoria_questions_get_comments_on_by_migration(ownership_template):
    from importlib import import_module

    from django.apps import apps as global_apps

    from apps.catalog.models import Area, Department

    consul = Department.objects.create(code="CONSUL", name="Consultoría")
    other = Department.objects.create(code="ANALIT", name="Analítica")
    area_c = Area.objects.create(code="ANAL", name="Analista", department=consul)
    ownership_template.area.department = other
    ownership_template.area.save()
    other_tpl = ownership_template
    from apps.questionnaires.models import QuestionnaireTemplate, Section

    tpl_c = QuestionnaireTemplate.objects.create(kind="OWNERSHIP", area=area_c, version=1, status="ARCHIVADO")
    Question.objects.create(section=Section.objects.create(template=tpl_c, title="S", order=1), order=1, title="C1")

    import_module("apps.questionnaires.migrations.0009_question_allow_comment").enable_for_consultoria(global_apps, None)

    assert Question.objects.filter(section__template=tpl_c, allow_comment=True).count() == 1
    assert not Question.objects.filter(section__template=other_tpl, allow_comment=True).exists()
