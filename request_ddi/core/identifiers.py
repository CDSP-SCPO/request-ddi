"""Identifiants d'enquêtes (`Id` en terminologie DDI-L).

Un identifiant est un DOI de la forme `doi:10.xxxx/yyyy`.
"""

DOI_PREFIX = "doi:"


def is_doi(survey_id):
    return bool(survey_id) and survey_id.startswith(DOI_PREFIX)
