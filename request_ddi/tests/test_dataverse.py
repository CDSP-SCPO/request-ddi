from unittest import mock

import requests
from django.test import SimpleTestCase

from request_ddi.core.dataverse import (
    dataverse_server_from_url,
    fetch_dataverse_metadata,
    fill_study_from_dataverse,
)
from request_ddi.core.exceptions import DataImportError


def primitive(name, value):
    return {"typeName": name, "multiple": False, "typeClass": "primitive", "value": value}


def compound(name, entries):
    return {"typeName": name, "multiple": True, "typeClass": "compound", "value": entries}


def dataset_payload(**overrides):
    """Reduced version of the JSON returned by `/api/datasets/:persistentId`."""
    citation = [
        primitive("title", "Baromètre nucléaire (2005)"),
        compound(
            "author",
            [
                {"authorName": primitive("authorName", "Pagès, Jean-Pierre")},
                {"authorName": primitive("authorName", "Agrafiotis, Démosthène")},
            ],
        ),
        compound(
            "producer",
            [
                {"producerName": primitive("producerName", "Pagès, Jean-Pierre")},
                {"producerName": primitive("producerName", "Morlat, Georges")},
            ],
        ),
        compound(
            "distributor",
            [{"distributorName": primitive("distributorName", "Sciences Po, CDSP, CNRS")}],
        ),
        compound(
            "datasetContact",
            [{"datasetContactEmail": primitive("datasetContactEmail", "info@example.org")}],
        ),
    ]
    geospatial = [
        compound(
            "geographicCoverage",
            [
                {
                    "country": primitive("country", "France"),
                    "otherGeographicCoverage": primitive(
                        "otherGeographicCoverage", "France métropolitaine hors Corse"
                    ),
                }
            ],
        )
    ]
    socialscience = [primitive("unitOfAnalysis", ["Individual"])]
    version = {
        "productionDate": "2005-12",
        "distributionDate": "2018-10",
        "metadataBlocks": {
            "citation": {"fields": citation},
            "geospatial": {"fields": geospatial},
            "socialscience": {"fields": socialscience},
        },
        "files": [
            {
                "dataFile": {
                    "id": 5,
                    "filename": "data.tab",
                    "contentType": "text/tab-separated-values",
                }
            },
            {"dataFile": {"id": 116, "filename": "ddi.xml", "contentType": "application/xml"}},
        ],
    }
    version.update(overrides)
    return {"data": {"metadataLanguage": "fr", "latestVersion": version}}


def mock_response(payload, status_error=None):
    response = mock.Mock()
    response.json.return_value = payload
    if status_error:
        response.raise_for_status.side_effect = status_error
    return response


class FetchDataverseMetadataTest(SimpleTestCase):
    def fetch(self, payload):
        with mock.patch(
            "request_ddi.core.dataverse.requests.get", return_value=mock_response(payload)
        ) as get:
            metadata = fetch_dataverse_metadata("doi:10.21410/7E4/X", "https://dv.test/")
        return metadata, get

    def test_full_payload(self):
        metadata, get = self.fetch(dataset_payload())

        get.assert_called_once_with(
            "https://dv.test/api/datasets/:persistentId",
            params={"persistentId": "doi:10.21410/7E4/X"},
            timeout=30,
        )
        self.assertEqual(metadata["title"], "Baromètre nucléaire (2005)")
        self.assertEqual(metadata["xml_lang"], "fr")
        self.assertEqual(metadata["author"], "Pagès, Jean-Pierre; Agrafiotis, Démosthène")
        self.assertEqual(metadata["producer"], "Pagès, Jean-Pierre; Morlat, Georges")
        self.assertEqual(metadata["distributor"], "Sciences Po, CDSP, CNRS")
        self.assertEqual(metadata["contact"], "info@example.org")
        self.assertEqual(metadata["geographic_coverage"], "France métropolitaine hors Corse")
        self.assertEqual(metadata["geographic_unit"], "France")
        self.assertEqual(metadata["unit_of_analysis"], "Individual")
        self.assertEqual(metadata["start_date"], "2005-12")
        self.assertEqual(metadata["date_last_version"], "2018-10")
        self.assertEqual(metadata["xml_file_id"], 116)

    def test_missing_blocks_and_fields_give_empty_values(self):
        payload = dataset_payload(
            metadataBlocks={"citation": {"fields": [primitive("title", "Seul le titre")]}},
            files=[],
        )
        del payload["data"]["latestVersion"]["productionDate"]
        del payload["data"]["latestVersion"]["distributionDate"]

        metadata, _ = self.fetch(payload)

        self.assertEqual(metadata["title"], "Seul le titre")
        for key in (
            "author",
            "producer",
            "distributor",
            "contact",
            "geographic_coverage",
            "geographic_unit",
            "unit_of_analysis",
            "start_date",
            "date_last_version",
        ):
            self.assertEqual(metadata[key], "", key)
        self.assertIsNone(metadata["xml_file_id"])

    def test_unit_of_analysis_as_string(self):
        payload = dataset_payload()
        social = payload["data"]["latestVersion"]["metadataBlocks"]["socialscience"]
        social["fields"] = [primitive("unitOfAnalysis", "Household")]

        metadata, _ = self.fetch(payload)

        self.assertEqual(metadata["unit_of_analysis"], "Household")


class DataverseValuesNormalisationTest(SimpleTestCase):
    def fetch(self, payload):
        with mock.patch(
            "request_ddi.core.dataverse.requests.get", return_value=mock_response(payload)
        ):
            return fetch_dataverse_metadata("doi:10.21410/7E4/X", "https://dv.test")

    def citation(self, payload):
        return payload["data"]["latestVersion"]["metadataBlocks"]["citation"]["fields"]

    def test_author_affiliation_like_the_xml_parser(self):
        payload = dataset_payload()
        fields = self.citation(payload)
        fields[:] = [f for f in fields if f["typeName"] != "author"]
        fields.append(
            compound(
                "author",
                [
                    {
                        "authorName": primitive("authorName", "Pagès, Jean-Pierre"),
                        "authorAffiliation": primitive("authorAffiliation", "Sciences Po"),
                    },
                    {"authorName": primitive("authorName", "Agrafiotis, Démosthène")},
                ],
            )
        )
        self.assertEqual(
            self.fetch(payload)["author"],
            "Pagès, Jean-Pierre (Sciences Po); Agrafiotis, Démosthène",
        )

    def test_contact_keeps_the_first_email_only(self):
        payload = dataset_payload()
        fields = self.citation(payload)
        fields[:] = [f for f in fields if f["typeName"] != "datasetContact"]
        fields.append(
            compound(
                "datasetContact",
                [
                    {"datasetContactName": primitive("datasetContactName", "Sans email")},
                    {"datasetContactEmail": primitive("datasetContactEmail", "a@example.org")},
                    {"datasetContactEmail": primitive("datasetContactEmail", "b@example.org")},
                ],
            )
        )
        self.assertEqual(self.fetch(payload)["contact"], "a@example.org")

    def test_unparseable_dates_are_dropped(self):
        payload = dataset_payload(productionDate="vers 2005", distributionDate="2018-13-45")
        metadata = self.fetch(payload)
        self.assertEqual(metadata["start_date"], "")
        self.assertEqual(metadata["date_last_version"], "")

    def test_start_date_falls_back_to_time_period_covered(self):
        payload = dataset_payload(productionDate="")
        self.citation(payload).append(
            compound(
                "timePeriodCovered",
                [{"timePeriodCoveredStart": primitive("timePeriodCoveredStart", "2004-06")}],
            )
        )
        self.assertEqual(self.fetch(payload)["start_date"], "2004-06")

    def test_long_values_are_truncated_to_the_database_limit(self):
        payload = dataset_payload()
        fields = self.citation(payload)
        fields[:] = [f for f in fields if f["typeName"] != "producer"]
        fields.append(
            compound("producer", [{"producerName": primitive("producerName", "P" * 900)}])
        )
        self.assertEqual(len(self.fetch(payload)["producer"]), 510)


class FillStudyFromDataverseTest(SimpleTestCase):
    def survey(self, **values):
        survey = dict.fromkeys(
            (
                "title",
                "lang",
                "authors",
                "producer",
                "distributor",
                "start_date",
                "geographic_coverage",
                "geographic_unit",
                "unit_of_analysis",
                "contact",
                "date_last_version",
            ),
            "",
        )
        survey.update(id="doi:10.21410/7E4/X", **values)
        return survey

    def fill(self, survey, payload=None, **kwargs):
        with mock.patch(
            "request_ddi.core.dataverse.requests.get",
            return_value=mock_response(payload or dataset_payload(), **kwargs),
        ):
            return fill_study_from_dataverse(survey, "https://dv.test")

    def test_only_empty_fields_are_filled(self):
        survey = self.survey(title="Mon titre")

        filled = self.fill(survey)

        self.assertEqual(survey["title"], "Mon titre")
        self.assertNotIn("title", filled)
        self.assertEqual(survey["authors"], "Pagès, Jean-Pierre; Agrafiotis, Démosthène")
        self.assertEqual(survey["lang"], "fr")
        self.assertEqual(survey["start_date"], "2005-12")

    def test_no_request_when_everything_is_filled(self):
        survey = self.survey(
            **dict.fromkeys(
                (
                    "title",
                    "lang",
                    "authors",
                    "producer",
                    "distributor",
                    "start_date",
                    "geographic_coverage",
                    "geographic_unit",
                    "unit_of_analysis",
                    "contact",
                ),
                "x",
            )
        )
        with mock.patch("request_ddi.core.dataverse.requests.get") as get:
            filled = fill_study_from_dataverse(survey, "https://dv.test")
        self.assertEqual(filled, [])
        get.assert_not_called()

    def test_http_error_becomes_data_import_error(self):
        error = requests.HTTPError("404 Client Error")
        with self.assertRaisesMessage(DataImportError, "Impossible de récupérer"):
            self.fill(self.survey(), status_error=error)

    def test_unexpected_payload_becomes_data_import_error(self):
        with self.assertRaises(DataImportError):
            self.fill(self.survey(), payload={"data": {}})


class DataverseServerFromUrlTest(SimpleTestCase):
    def test_keeps_scheme_and_domain(self):
        for url in (
            "https://data.sciencespo.fr",
            "https://data.sciencespo.fr/",
            "https://data.sciencespo.fr/dataset.xhtml?persistentId=doi:10.1/a",
            "https://data.sciencespo.fr/api/access/datafile/116",
        ):
            self.assertEqual(dataverse_server_from_url(url), "https://data.sciencespo.fr")

    def test_invalid_urls(self):
        for url in ("data.sciencespo.fr", "ftp://x.org", "pas une url", ""):
            self.assertIsNone(dataverse_server_from_url(url))
