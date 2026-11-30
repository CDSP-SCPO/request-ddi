import csv
import io
from unittest import mock

import requests
from django.core.files.uploadedfile import SimpleUploadedFile
from django.tasks.base import TaskResultStatus
from django.test import SimpleTestCase
from django.urls import reverse

from request_ddi.core.csv_parser import parse_survey_csv
from request_ddi.core.exceptions import DataImportError
from request_ddi.core.models import (
    BindingSurveyRepresentedVariable,
    BindingVariableCategoryStat,
    Category,
    Survey,
)

from .mixins import MockElasticsearchMixin
from .test_import_views import BaseUploadTest
from .utils import wait_task

STUDY_HEADERS = (
    "Id,Lang,Title,Author,Producer,Distributor,StartDate,GeographicCoverage,"
    "GeographicUnit,UnitOfAnalysis,Contact,Group,SubGroup,Url"
)
QUESTION_HEADERS = (
    "QuestionName,QuestionText,RepresentationType,CodeList,VariableName,VariableLabel,"
    "Univers,MissingValue,Notes"
)


def make_csv(
    study="doi:10.1234/csv,fr,Enquête CSV,Auteur,Producteur,Distrib,2020,France,Region,Individu,a@b.fr,Données,Panel,",
    variables=(
        'Q1,Vous êtes ?,code,"1, Un homme, 10|2, Une femme, 20",q1,Sexe,,"9999, N\'a pas répondu",',
        "Q2,Quel âge ?,numeric,,q2,Âge,,,une note",
    ),
):
    lines = [
        "STUDY INFORMATION" + "," * 12,
        STUDY_HEADERS,
        study,
        "QUESTION INFORMATION" + "," * 12,
        QUESTION_HEADERS,
        *variables,
    ]
    return "\n".join(lines) + "\n"


class ParseSurveyCsvTest(SimpleTestCase):
    def test_parses_study_information(self):
        survey = parse_survey_csv(make_csv())
        self.assertEqual(survey["id"], "doi:10.1234/csv")
        self.assertEqual(survey["title"], "Enquête CSV")
        self.assertEqual(survey["lang"], "fr")
        self.assertEqual(survey["authors"], "Auteur")
        self.assertEqual(survey["group"], "Données")
        self.assertEqual(survey["subGroup"], "Panel")
        self.assertEqual(survey["start_date"], "2020")
        self.assertEqual(survey["date_last_version"], "")

    def test_parses_variables_like_the_xml_parser(self):
        variables = parse_survey_csv(make_csv())["variables"]
        self.assertEqual(len(variables), 2)
        q1 = variables[0]
        self.assertEqual(q1["name"], "q1")
        self.assertEqual(q1["label"], "Sexe")
        self.assertEqual(q1["text"], "Vous êtes ?")
        self.assertEqual(
            q1["categories"],
            [
                {"code": "1", "label": "Un homme", "stat": 10, "missing": False},
                {"code": "2", "label": "Une femme", "stat": 20, "missing": False},
                {"code": "9999", "label": "N'a pas répondu", "stat": 0, "missing": True},
            ],
        )
        self.assertEqual(variables[1]["notes"], "une note")
        self.assertEqual(variables[1]["categories"], [])

    def test_code_list_without_count(self):
        csv_text = make_csv(variables=('Q1,Texte,code,"1, Oui|2, Non",q1,Label,,,',))
        categories = parse_survey_csv(csv_text)["variables"][0]["categories"]
        self.assertEqual([c["stat"] for c in categories], [0, 0])
        self.assertEqual([c["label"] for c in categories], ["Oui", "Non"])

    def test_label_containing_a_comma_is_kept(self):
        csv_text = make_csv(variables=('Q1,Texte,code,"1, Oui, tout à fait, 5",q1,Label,,,',))
        category = parse_survey_csv(csv_text)["variables"][0]["categories"][0]
        self.assertEqual(category["label"], "Oui, tout à fait")
        self.assertEqual(category["stat"], 5)

    def test_local_id_is_accepted(self):
        study = "local:request/VICO,fr,Titre,,,,,,,,,Données,Panel,"
        self.assertEqual(parse_survey_csv(make_csv(study=study))["id"], "local:request/VICO")

    def test_semicolon_delimiter(self):
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";")
        writer.writerow(["STUDY INFORMATION"])
        writer.writerow(STUDY_HEADERS.split(","))
        writer.writerow(
            ["doi:10.1234/csv", "fr", "Titre", "", "", "", "", "", "", "", "", "Données", "Panel"]
        )
        writer.writerow(["QUESTION INFORMATION"])
        writer.writerow(QUESTION_HEADERS.split(","))
        writer.writerow(["Q1", "Texte", "code", "1, Oui, 3|2, Non", "q1", "Label", "", "", ""])
        survey = parse_survey_csv(buffer.getvalue())
        self.assertEqual(survey["id"], "doi:10.1234/csv")
        self.assertEqual(survey["variables"][0]["categories"][0]["stat"], 3)

    def test_blank_lines_and_padding_are_ignored(self):
        text = make_csv() + "\n" + "," * 12 + "\n\n"
        self.assertEqual(len(parse_survey_csv(text)["variables"]), 2)

    def test_variable_without_text_nor_categories_is_kept(self):
        # Comme en XML, c'est l'import qui ignore ensuite ces variables.
        csv_text = make_csv(variables=("idpanel,,text,,idpanel,Identifiant,,,",))
        variable = parse_survey_csv(csv_text)["variables"][0]
        self.assertEqual(variable["text"], "")
        self.assertEqual(variable["categories"], [])

    def assert_error(self, text, expected):
        with self.assertRaises(DataImportError) as ctx:
            parse_survey_csv(text)
        self.assertTrue(
            any(expected in error for error in ctx.exception.errors), ctx.exception.errors
        )

    def test_missing_banner(self):
        self.assert_error("a,b\n1,2\n", "STUDY INFORMATION")

    def test_missing_question_banner(self):
        self.assert_error("STUDY INFORMATION\n" + STUDY_HEADERS + "\n", "QUESTION INFORMATION")

    def test_missing_id_and_title(self):
        study = ",fr,,,,,,,,,,Données,Panel,"
        self.assert_error(make_csv(study=study), "'Id' est obligatoire")

    def test_invalid_url(self):
        study = "doi:10.1234/csv,fr,Titre,,,,,,,,,Données,Panel,pas une url"
        self.assert_error(make_csv(study=study), "Url 'pas une url' invalide")

    def test_title_required_without_url(self):
        for study in (
            "local:request/VICO,fr,,,,,,,,,,Données,Panel,",
            "doi:10.1234/csv,fr,,,,,,,,,,Données,Panel,",
        ):
            self.assert_error(make_csv(study=study), "'Title' est obligatoire")

    def test_title_optional_with_url(self):
        study = "doi:10.1234/csv,,,,,,,,,,,Données,Panel,https://data.sciencespo.fr"
        survey = parse_survey_csv(make_csv(study=study))
        self.assertEqual(survey["title"], "")
        self.assertEqual(survey["url"], "https://data.sciencespo.fr")

    def test_url_requires_a_doi(self):
        study = "local:request/VICO,fr,Titre,,,,,,,,,Données,Panel,https://data.sciencespo.fr"
        self.assert_error(make_csv(study=study), "qu'avec un Id de type DOI")

    def test_invalid_id(self):
        study = "local:request/with-hyphen,fr,Titre,,,,,,,,,Données,Panel,"
        self.assert_error(make_csv(study=study), "n'est pas valide")
        study = "1234/test,fr,Titre,,,,,,,,,Données,Panel,"
        self.assert_error(make_csv(study=study), "n'est pas valide")

    def test_invalid_start_date(self):
        study = "doi:1/a,fr,Titre,,,,pas-une-date,,,,,Données,Panel,"
        self.assert_error(make_csv(study=study), "StartDate")

    def test_missing_variable_name(self):
        self.assert_error(make_csv(variables=("Q1,Texte,text,,,Label,,,",)), "'VariableName'")

    def test_duplicate_variable_name(self):
        variables = ("Q1,T,text,,q1,L,,,", "Q2,T,text,,q1,L,,,")
        self.assert_error(make_csv(variables=variables), "déjà utilisé")

    def test_invalid_representation_type(self):
        self.assert_error(make_csv(variables=("Q1,T,date,,q1,L,,,",)), "RepresentationType")

    def test_code_type_requires_code_list(self):
        self.assert_error(make_csv(variables=("Q1,T,code,,q1,L,,,",)), "CodeList est vide")

    def test_invalid_code_entry(self):
        self.assert_error(make_csv(variables=('Q1,T,code,"1",q1,L,,,',)), "invalide dans CodeList")

    def test_no_variables(self):
        self.assert_error(make_csv(variables=()), "Aucune variable")

    def test_all_errors_are_reported_at_once(self):
        variables = ("Q1,T,date,,q1,L,,,", "Q2,T,code,,q2,L,,,")
        with self.assertRaises(DataImportError) as ctx:
            parse_survey_csv(make_csv(variables=variables))
        self.assertEqual(len(ctx.exception.errors), 2)


class SurveyCSVImportViewTest(MockElasticsearchMixin, BaseUploadTest):
    url = "request_ddi:import_survey_csv"

    def post_csv(self, text, name="survey.csv", **extra):
        csv_file = SimpleUploadedFile(name, text.encode("utf-8"), content_type="text/csv")
        return self.client.post(reverse(self.url), {"csv_file": csv_file, **extra})

    def test_get_page(self):
        response = self.client.get(reverse(self.url))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Import via CSV")

    def test_non_staff_is_refused(self):
        self.client.logout()
        response = self.client.get(reverse(self.url))
        self.assertNotEqual(response.status_code, 200)

    def test_import_survey(self):
        response = self.post_csv(make_csv())
        task_status, _ = wait_task()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "success")
        self.assertEqual(task_status, TaskResultStatus.SUCCESSFUL)

        survey = Survey.objects.get(external_ref="doi:10.1234/csv")
        self.assertEqual(survey.name, "Enquête CSV")
        self.assertEqual(survey.subcollection.name, "Panel")
        self.assertEqual(survey.subcollection.collection.name, "Données")
        self.assertEqual(survey.start_date.year, 2020)
        self.assertEqual(
            sorted(
                BindingSurveyRepresentedVariable.objects.filter(survey=survey).values_list(
                    "variable_name", flat=True
                )
            ),
            ["q1", "q2"],
        )

    def test_categories_stats_and_missing_flag(self):
        self.post_csv(make_csv())
        wait_task()

        self.assertTrue(Category.objects.get(code="9999").missing)
        self.assertFalse(Category.objects.get(code="1").missing)
        binding = BindingSurveyRepresentedVariable.objects.get(variable_name="q1")
        stat = BindingVariableCategoryStat.objects.get(binding=binding, category__code="2")
        self.assertEqual(stat.stat, 20)

    def test_variable_without_text_nor_categories_is_not_imported(self):
        variables = ("Q1,Texte,text,,q1,Label,,,", "idpanel,,text,,idpanel,Identifiant,,,")
        self.post_csv(make_csv(variables=variables))
        wait_task()

        names = BindingSurveyRepresentedVariable.objects.values_list("variable_name", flat=True)
        self.assertEqual(list(names), ["q1"])

    def test_import_with_local_id(self):
        study = "local:request/VICO,fr,Panel VICO,,,,,,,,,Données,Panel,"
        response = self.post_csv(make_csv(study=study))
        task_status, _ = wait_task()

        self.assertEqual(response.json()["status"], "success")
        self.assertEqual(task_status, TaskResultStatus.SUCCESSFUL)
        self.assertTrue(Survey.objects.filter(external_ref="local:request/VICO").exists())

    def test_duplicate_is_skipped_without_force_import(self):
        self.post_csv(make_csv())
        wait_task()

        response = self.post_csv(make_csv())
        self.assertEqual(response.status_code, 207)
        self.assertEqual(response.json()["status"], "partial_success")
        self.assertEqual(Survey.objects.count(), 1)

    def test_force_import_updates_existing_survey(self):
        self.post_csv(make_csv())
        wait_task()

        study = "doi:10.1234/csv,fr,Titre modifié,A,P,D,2020,F,R,I,a@b.fr,Données,Panel,"
        response = self.post_csv(make_csv(study=study), force_import="on")
        task_status, _ = wait_task()

        self.assertEqual(response.json()["status"], "success")
        self.assertEqual(task_status, TaskResultStatus.SUCCESSFUL)
        self.assertEqual(Survey.objects.get(external_ref="doi:10.1234/csv").name, "Titre modifié")

    def test_invalid_file_returns_errors_with_filename(self):
        study = ",fr,,,,,,,,,,Données,Panel,"
        response = self.post_csv(make_csv(study=study), name="vico.csv")

        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertEqual(body["status"], "error")
        self.assertTrue(all(error.startswith("vico.csv : ") for error in body["errors"]))
        self.assertEqual(Survey.objects.count(), 0)

    def test_non_csv_extension_is_refused(self):
        response = self.post_csv(make_csv(), name="survey.txt")
        self.assertEqual(response.status_code, 400)

    def test_non_utf8_file_is_refused(self):
        csv_file = SimpleUploadedFile("latin.csv", "é".encode("latin-1"), content_type="text/csv")
        response = self.client.post(reverse(self.url), {"csv_file": csv_file})
        self.assertEqual(response.status_code, 400)
        self.assertIn("UTF-8", " ".join(response.json()["errors"]))

    def test_utf8_bom_is_accepted(self):
        csv_file = SimpleUploadedFile(
            "bom.csv", make_csv().encode("utf-8-sig"), content_type="text/csv"
        )
        response = self.client.post(reverse(self.url), {"csv_file": csv_file})
        wait_task()
        self.assertEqual(response.json()["status"], "success")


DATAVERSE_METADATA = {
    "title": "Titre Dataverse",
    "xml_lang": "fr",
    "author": "Auteur DV",
    "producer": "Producteur DV",
    "distributor": "Distributeur DV",
    "start_date": "2005-12",
    "geographic_coverage": "France",
    "geographic_unit": "France",
    "unit_of_analysis": "Individual",
    "contact": "dv@example.org",
    "date_last_version": "2018-10",
    "xml_file_id": 1,
}


class SurveyCSVDataverseCompletionTest(MockElasticsearchMixin, BaseUploadTest):
    url = "request_ddi:import_survey_csv"

    def post_csv(self, text):
        csv_file = SimpleUploadedFile("s.csv", text.encode("utf-8"), content_type="text/csv")
        return self.client.post(reverse(self.url), {"csv_file": csv_file})

    def test_empty_fields_are_completed_but_filled_ones_kept(self):
        study = "doi:10.1234/csv,,,Mon auteur,,,,,,,,Données,Panel,https://dataverse.test"
        with mock.patch(
            "request_ddi.core.dataverse.fetch_dataverse_metadata",
            return_value=dict(DATAVERSE_METADATA),
        ) as fetch:
            self.post_csv(make_csv(study=study))
            task_status, _ = wait_task()

        self.assertEqual(task_status, TaskResultStatus.SUCCESSFUL)
        fetch.assert_called_once_with("doi:10.1234/csv", "https://dataverse.test")
        survey = Survey.objects.get(external_ref="doi:10.1234/csv")
        self.assertEqual(survey.name, "Titre Dataverse")
        self.assertEqual(survey.author, "Mon auteur")
        self.assertEqual(survey.start_date.year, 2005)

    def test_url_column_selects_the_dataverse_server(self):
        study = (
            "doi:10.1234/csv,,,,,,,,,,,Données,Panel,"
            "https://dataverse.autre.org/dataset.xhtml?persistentId=doi:10.1234/csv"
        )
        with mock.patch(
            "request_ddi.core.dataverse.fetch_dataverse_metadata",
            return_value=dict(DATAVERSE_METADATA),
        ) as fetch:
            self.post_csv(make_csv(study=study))
            wait_task()
        fetch.assert_called_once_with("doi:10.1234/csv", "https://dataverse.autre.org")

    def test_dataverse_is_not_called_for_local_id(self):
        study = "local:request/VICO,fr,Panel VICO,,,,,,,,,Données,Panel,"
        with mock.patch("request_ddi.core.dataverse.fetch_dataverse_metadata") as fetch:
            self.post_csv(make_csv(study=study))
            wait_task()
        fetch.assert_not_called()

    def test_dataverse_error_fails_the_task(self):
        study = "doi:10.1234/csv,,,,,,,,,,,Données,Panel,https://dataverse.test"
        with mock.patch(
            "request_ddi.core.dataverse.fetch_dataverse_metadata",
            side_effect=requests.ConnectionError("down"),
        ):
            self.post_csv(make_csv(study=study))
            task_status, _ = wait_task()
        self.assertEqual(task_status, TaskResultStatus.FAILED)
        self.assertFalse(Survey.objects.filter(external_ref="doi:10.1234/csv").exists())
