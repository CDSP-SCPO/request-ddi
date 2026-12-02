from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from request_ddi.core.exceptions import (
    InvalidDOIError,
    UnsupportedDDISchemaError,
)
from request_ddi.core.identifiers import is_doi
from request_ddi.core.parser import (
    DDI_SCHEMA_CODEBOOK,
    DDI_SCHEMA_LIFECYCLE,
    detect_ddi_schema,
    extract_id_from_xml,
    fetch_and_parse_xml,
    parse_codebook_xml_file,
)


class IdentifierTests(SimpleTestCase):
    def test_is_doi(self):
        self.assertTrue(is_doi("doi:10.1234/test"))

    def test_is_not_doi(self):
        for bad in ("local:request/ENEF2017", "10.1234/test", "ENEF2017", "", None):
            self.assertFalse(is_doi(bad), bad)


class DDISchemaTests(TestCase):
    CODEBOOK = (
        '<codeBook xmlns="ddi:codebook:2_5"><IDNo>{id}</IDNo><titl>T</titl>'
        '<var name="Q1"><labl>L</labl><qstnLit>Q ?</qstnLit></var></codeBook>'
    )

    def test_detects_codebook_namespace(self):
        self.assertEqual(detect_ddi_schema(self.CODEBOOK.format(id="doi:1/a")), DDI_SCHEMA_CODEBOOK)

    def test_detects_lifecycle_namespace(self):
        xml = '<DDIInstance xmlns="ddi:instance:3_3"/>'
        self.assertEqual(detect_ddi_schema(xml), DDI_SCHEMA_LIFECYCLE)

    def test_lifecycle_import_is_not_supported_yet(self):
        with (
            self.assertRaises(UnsupportedDDISchemaError),
            patch(
                "request_ddi.core.parser.fetch_xml_from_remote",
                return_value='<DDIInstance xmlns="ddi:instance:3_3"/>',
            ),
        ):
            fetch_and_parse_xml({"id": "doi:1/a", "url": "https://example.com/x.xml"})

    def test_non_doi_id_is_rejected(self):
        xml = self.CODEBOOK.format(id="local:request/ENEF2017")
        with self.assertRaises(InvalidDOIError):
            parse_codebook_xml_file(xml)
        with self.assertRaises(InvalidDOIError):
            extract_id_from_xml(xml)
