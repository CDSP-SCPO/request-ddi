"""Parser pour l'import d'une enquête décrite par un seul fichier CSV.

Le fichier contient deux blocs, séparés par des lignes de bandeau :

    STUDY INFORMATION
    Id,Lang,Title,...,Group,SubGroup        <- en-têtes
    doi:10.xxxx/yyyy,fr,Mon enquête,...     <- valeurs (une seule ligne)
    QUESTION INFORMATION
    QuestionName,QuestionText,...           <- en-têtes
    q1,Vous êtes ?,code,...                 <- une ligne par variable

Le résultat est un dictionnaire de même forme que celui de `parse_codebook_xml_file`
(voir `request_ddi.core.parser`), afin que `import_data` traite une enquête issue d'un
CSV exactement comme une enquête issue d'un XML DDI-C.
"""

import csv
import io
import re

from request_ddi.utils.datetime import parse_date

from .dataverse import dataverse_server_from_url
from .exceptions import DataImportError, InvalidDateError
from .identifiers import is_doi, is_valid_survey_id

STUDY_BANNER = "study information"
QUESTION_BANNER = "question information"

# Colonne CSV (en minuscules) -> clé du dictionnaire retourné
STUDY_COLUMNS = {
    "id": "id",
    "lang": "lang",
    "title": "title",
    "author": "authors",
    "producer": "producer",
    "distributor": "distributor",
    "startdate": "start_date",
    "geographiccoverage": "geographic_coverage",
    "geographicunit": "geographic_unit",
    "unitofanalysis": "unit_of_analysis",
    "contact": "contact",
    "group": "group",
    "subgroup": "subGroup",
    "url": "url",
}
REQUIRED_STUDY_COLUMNS = ("id", "group", "subgroup")
# `title` est aussi obligatoire quand l'Id n'est pas un DOI : pour un DOI, les champs
# vides sont complétés depuis Dataverse au moment de l'import.
REQUIRED_VALUES = ("id", "group", "subgroup")
DISPLAY_NAMES = {
    "id": "Id",
    "title": "Title",
    "group": "Group",
    "subgroup": "SubGroup",
    "variablename": "VariableName",
}

REPRESENTATION_TYPES = ("code", "text", "numeric", "autre")

# "9999, N'a pas répondu, 12" -> libellé "N'a pas répondu" et effectif 12
_TRAILING_COUNT_RE = re.compile(r"^(?P<label>.*),\s*(?P<count>\d+)$", re.DOTALL)


def parse_survey_csv(text):
    """Parse le contenu texte d'un CSV d'enquête et retourne le dictionnaire de l'enquête.

    Lève `DataImportError` avec la liste de toutes les erreurs trouvées (avec numéro de
    ligne) si le fichier est invalide.
    """
    errors = []
    rows = _read_rows(text)

    study_index = _find_banner(rows, STUDY_BANNER, 0)
    if study_index is None:
        msg = f"Bandeau '{STUDY_BANNER.upper()}' introuvable."
        raise DataImportError(msg, errors=[msg])
    question_index = _find_banner(rows, QUESTION_BANNER, study_index + 1)
    if question_index is None:
        msg = f"Bandeau '{QUESTION_BANNER.upper()}' introuvable."
        raise DataImportError(msg, errors=[msg])

    survey = _parse_study_block(rows[study_index + 1 : question_index], errors)
    survey["variables"] = _parse_variables(rows[question_index + 1 :], errors)

    if errors:
        msg = "Le fichier CSV contient des erreurs"
        raise DataImportError(msg, errors=errors)
    return survey


def _read_rows(text):
    """Retourne la liste de (numéro de ligne, cellules nettoyées) du CSV."""
    lines = [line for line in text.splitlines() if line.strip()]
    delimiter = _detect_delimiter(lines[1] if len(lines) > 1 else (lines[0] if lines else ""))
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    # csv.reader renvoie [] pour une ligne totalement vide : on l'écarte ici.
    return [(reader.line_num, [cell.strip() for cell in row]) for row in reader if row]


def _detect_delimiter(header_line):
    """Choisit le séparateur le plus fréquent de la ligne d'en-têtes (`,`, `;` ou tab)."""
    return max((",", ";", "\t"), key=header_line.count)


def _is_empty(cells):
    return not any(cells)


def _find_banner(rows, banner, start):
    for index in range(start, len(rows)):
        cells = rows[index][1]
        if cells and cells[0].lower() == banner:
            return index
    return None


def _header_index(header_cells):
    return {cell.lower(): i for i, cell in enumerate(header_cells) if cell}


def _cell(cells, index, column):
    position = index.get(column)
    if position is None or position >= len(cells):
        return ""
    return cells[position]


def _parse_study_block(block, errors):
    """`block` contient la ligne d'en-têtes puis la ligne de valeurs de l'enquête."""
    survey = dict.fromkeys(STUDY_COLUMNS.values(), "")
    survey["date_last_version"] = ""

    if len(block) < 2:  # noqa: PLR2004
        errors.append("Bloc STUDY INFORMATION incomplet : en-têtes et valeurs attendus.")
        return survey

    # La ligne d'en-têtes est suivie de la ligne de valeurs, même si elle est presque vide.
    _, header_cells = block[0]
    line_no, values = block[1]
    index = _header_index(header_cells)

    missing = [DISPLAY_NAMES[col] for col in REQUIRED_STUDY_COLUMNS if col not in index]
    if missing:
        errors.append(f"Colonnes manquantes dans STUDY INFORMATION : {', '.join(missing)}")
        return survey

    for column, key in STUDY_COLUMNS.items():
        survey[key] = _cell(values, index, column)

    for column in REQUIRED_VALUES:
        if not _cell(values, index, column):
            errors.append(
                f"Ligne {line_no} : la valeur de '{DISPLAY_NAMES[column]}' est obligatoire."
            )

    _validate_study_values(survey, line_no, errors)
    return survey


def _validate_study_values(survey, line_no, errors):
    survey_id = survey["id"]
    if survey_id and not is_valid_survey_id(survey_id):
        errors.append(
            f"Ligne {line_no} : l'Id '{survey_id}' n'est pas valide (attendu : 'doi:...' ou "
            "'local:request/<identifiant alphanumérique>')."
        )

    url = survey["url"]
    if url and not dataverse_server_from_url(url):
        errors.append(f"Ligne {line_no} : Url '{url}' invalide (une URL http(s) est attendue).")
    elif url and survey_id and not is_doi(survey_id):
        errors.append(
            f"Ligne {line_no} : 'Url' ne peut être utilisée qu'avec un Id de type DOI "
            "(elle sert à retrouver l'enquête sur Dataverse à partir du DOI)."
        )
    elif not url and not survey["title"]:
        errors.append(
            f"Ligne {line_no} : 'Title' est obligatoire. Sans 'Url' (adresse de base du "
            "Dataverse, par exemple https://data.sciencespo.fr), les informations de l'enquête "
            "ne peuvent pas être récupérées automatiquement."
        )

    if survey["start_date"]:
        try:
            parse_date(survey["start_date"], survey_id)
        except InvalidDateError:
            errors.append(
                f"Ligne {line_no} : StartDate '{survey['start_date']}' invalide "
                "(formats acceptés : AAAA, AAAA-MM, AAAA-MM-JJ)."
            )


def _parse_variables(block, errors):
    block = [row for row in block if not _is_empty(row[1])]
    if not block:
        errors.append("Aucune variable trouvée dans QUESTION INFORMATION.")
        return []

    _, header_cells = block[0]
    index = _header_index(header_cells)
    if "variablename" not in index:
        errors.append("Colonne manquante dans QUESTION INFORMATION : VariableName")
        return []

    variables = []
    seen = {}
    for line_no, cells in block[1:]:
        if _is_empty(cells):
            continue

        name = _cell(cells, index, "variablename")
        if not name:
            errors.append(f"Ligne {line_no} : 'VariableName' est obligatoire.")
            continue
        if name in seen:
            errors.append(
                f"Ligne {line_no} : VariableName '{name}' déjà utilisé ligne {seen[name]}."
            )
            continue
        seen[name] = line_no

        code_list = _cell(cells, index, "codelist")
        representation = _cell(cells, index, "representationtype").lower()
        if representation and representation not in REPRESENTATION_TYPES:
            errors.append(
                f"Ligne {line_no} : RepresentationType '{representation}' invalide "
                f"(valeurs acceptées : {', '.join(REPRESENTATION_TYPES)})."
            )
        if representation == "code" and not code_list:
            errors.append(
                f"Ligne {line_no} : la variable '{name}' est de type 'code' mais sa "
                "CodeList est vide."
            )

        categories = _parse_codes(code_list, line_no, "CodeList", errors, missing=False)
        categories += _parse_codes(
            _cell(cells, index, "missingvalue"), line_no, "MissingValue", errors, missing=True
        )

        # QuestionName et RepresentationType sont lus et validés mais pas conservés : le
        # XML DDI-C n'a pas d'équivalent et il n'existe pas de champ en base pour l'instant.
        variables.append(
            {
                "name": name,
                "label": _cell(cells, index, "variablelabel"),
                "text": _cell(cells, index, "questiontext"),
                "categories": categories,
                "universe": _cell(cells, index, "univers"),
                "notes": _cell(cells, index, "notes"),
            }
        )

    if not variables and not errors:
        errors.append("Aucune variable trouvée dans QUESTION INFORMATION.")
    return variables


def _parse_codes(value, line_no, column, errors, *, missing):
    """Parse `code, libellé[, effectif] | code, libellé[, effectif] | ...`."""
    categories = []
    for raw_entry in value.split("|"):
        entry = raw_entry.strip()
        if not entry:
            continue

        code, _, rest = entry.partition(",")
        code = code.strip()
        label = rest.strip()
        stat = 0

        match = _TRAILING_COUNT_RE.match(label)
        if match and match.group("label").strip():
            label = match.group("label").strip()
            stat = int(match.group("count"))

        if not code or not label:
            errors.append(
                f"Ligne {line_no} : entrée '{entry}' invalide dans {column} "
                "(format attendu : 'code, libellé' ou 'code, libellé, effectif')."
            )
            continue

        categories.append({"code": code, "label": label, "stat": stat, "missing": missing})
    return categories
