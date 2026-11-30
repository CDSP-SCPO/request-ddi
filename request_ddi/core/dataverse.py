from urllib.parse import urlsplit

import requests

from .exceptions import DataImportError


def _get_field(fields, type_name):
    for f in fields:
        if f["typeName"] == type_name:
            return f["value"]
    return None


def _extract_compound(fields, type_name, subfield):
    values = _get_field(fields, type_name)
    if not values:
        return ""
    return "; ".join(entry[subfield]["value"] for entry in values if subfield in entry)


def _find_xml_file_id(files):
    for f in files:
        df = f["dataFile"]
        if (
            df.get("contentType") == "application/xml"
            or df.get("originalFileFormat", "").lower() == "ddi"
            or df.get("filename", "").lower().endswith(".xml")
        ):
            return df["id"]
    return None


def fetch_dataverse_metadata(doi, dataverse_server):
    """
    Appelle l'API Dataverse pour un DOI donné.
    Retourne un dict avec tous les champs Survey + xml_file_id.
    Lève requests.HTTPError si la réponse n'est pas 2xx.
    """
    url = f"{dataverse_server.rstrip('/')}/api/datasets/:persistentId"
    r = requests.get(url, params={"persistentId": doi}, timeout=30)
    r.raise_for_status()
    data = r.json()["data"]
    version = data["latestVersion"]
    fields = version["metadataBlocks"]["citation"]["fields"]
    geo_fields = version["metadataBlocks"].get("geospatial", {}).get("fields", [])
    social_fields = version["metadataBlocks"].get("socialscience", {}).get("fields", [])

    geo_coverage_values = _get_field(geo_fields, "geographicCoverage") or []
    geographic_coverage = "; ".join(
        entry.get("otherGeographicCoverage", {}).get("value", "")
        for entry in geo_coverage_values
        if "otherGeographicCoverage" in entry
    )
    geographic_unit = "; ".join(
        entry.get("country", {}).get("value", "")
        for entry in geo_coverage_values
        if "country" in entry
    )

    unit_raw = _get_field(social_fields, "unitOfAnalysis")
    unit_of_analysis = "; ".join(unit_raw) if isinstance(unit_raw, list) else (unit_raw or "")

    xml_file_id = _find_xml_file_id(version.get("files", []))

    return {
        "title": _get_field(fields, "title") or "",
        "xml_lang": data.get("metadataLanguage", ""),
        "author": _extract_compound(fields, "author", "authorName"),
        "producer": _extract_compound(fields, "producer", "producerName"),
        "distributor": _extract_compound(fields, "distributor", "distributorName"),
        "start_date": version.get("productionDate", ""),
        "geographic_coverage": geographic_coverage,
        "geographic_unit": geographic_unit,
        "unit_of_analysis": unit_of_analysis,
        "contact": _extract_compound(fields, "datasetContact", "datasetContactEmail"),
        "date_last_version": version.get("distributionDate", ""),
        "xml_file_id": xml_file_id,
    }


def download_xml_content(dataverse_server, xml_file_id):
    """
    Télécharge le fichier XML DDI depuis Dataverse.
    Retourne le contenu XML sous forme de texte.
    Lève requests.HTTPError en cas d'échec.
    """
    url = f"{dataverse_server.rstrip('/')}/api/access/datafile/{xml_file_id}"
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return r.text


# Clé du dictionnaire `fetch_dataverse_metadata` -> clé du dictionnaire d'une enquête
_SURVEY_FIELDS = {
    "title": "title",
    "xml_lang": "lang",
    "author": "authors",
    "producer": "producer",
    "distributor": "distributor",
    "start_date": "start_date",
    "geographic_coverage": "geographic_coverage",
    "geographic_unit": "geographic_unit",
    "unit_of_analysis": "unit_of_analysis",
    "contact": "contact",
    "date_last_version": "date_last_version",
}

# Dataverse is only queried when one of these is empty (date_last_version is always empty
# in a CSV, so it is completed on the way but does not trigger a request by itself).
_CHECKED_FIELDS = tuple(k for k in _SURVEY_FIELDS.values() if k != "date_last_version")


def fill_study_from_dataverse(survey_data, dataverse_server):
    """Complète les champs vides de `survey_data` avec les métadonnées Dataverse du DOI.

    Les valeurs déjà renseignées (par exemple dans le CSV) ne sont jamais écrasées.
    Retourne la liste des clés complétées. Lève `DataImportError` si Dataverse est
    injoignable ou ne connaît pas le DOI.
    """
    survey_id = survey_data["id"]
    # Dataverse expects the persistent id with its "doi:" prefix.
    if not any(not survey_data.get(key) for key in _CHECKED_FIELDS):
        return []
    try:
        metadata = fetch_dataverse_metadata(survey_id, dataverse_server)
    except (requests.RequestException, KeyError, ValueError) as exc:
        msg = (
            f"Impossible de récupérer les métadonnées de {survey_id} sur {dataverse_server} : {exc}"
        )
        raise DataImportError(msg) from exc

    filled = []
    for source_key, key in _SURVEY_FIELDS.items():
        if not survey_data.get(key) and metadata.get(source_key):
            survey_data[key] = metadata[source_key]
            filled.append(key)
    return filled


def dataverse_server_from_url(url):
    """Retourne `schéma://domaine` d'une URL (page du dataset ou fichier XML Dataverse).

    Retourne None si l'URL n'est pas une URL http(s) valide.
    """
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"
