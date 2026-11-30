# Upload Survey Data into ReQuest

## Input file spec

Currently ReQuest app supports input data file in CSV format that must have following
columns:

- id
- group
- subGroup

In addition to above three columns, an optional column `url` can be provided.

The column `id` is the identifier of the survey. It is either a DOI (_e.g._
`doi:10.21410/7E4/AAZEFB`) or, when the survey has no DOI, a local identifier of the form
`local:request/<unique identifier>`. The `<unique identifier>` must be strictly
alphanumeric, without any spaces, hyphens, underscores, etc. (_e.g._
`local:request/ENEF2017`, for instance the short name of the survey). This prefix
allows the application to tell real DOIs, for which a link to the source is created,
from internal identifiers. The identifier in the CSV must match the one found in the
`IDNo` element of the XML file.
The significance of all columns except `url` can be found in this [document](https://docs.google.com/spreadsheets/d/e/2PACX-1vTqH1js1tPp9y15FZzrYSvUEIsqWHt-gITP9jfjSbI2ch-SJqMQ4zvPi-2B37JqD-wJb9aGul4UAsiW/pubhtml?gid=1610368963&single=true).
The column `url` must provide a **direct URL** to fetch the DDI-C XML file from the underlying
data cataloging software. Finding the URL of the XML file is data cataloging software
specific task.

For instance, for Dataverse, this URL can be easily fetched by visiting the following
page `https://<DATAVERSE_URL>/api/datasets/export?exporter=ddi&persistentId=<DOI>` where
`DATAVERSE_URL` is the base URL of Dataverse instance (_e.g._ `data.sciencespo.fr`) and
`DOI` must be a valid DOI (_e.g._ `doi:10.21410/7E4/AAZEFB`). This will present a DDI-C
XML file where the element `otherMat` will contain the URL for XML containing
variable level metadata.

For instance, by navigating to
`https://data.sciencespo.fr/api/datasets/export?exporter=ddi&persistentId=doi%3A10.21410/7E4/AAZEFB`
and inspecting `otherMat` elements, following XML file element can be found.

```xml
<otherMat ID="f9219" URI="https://data.sciencespo.fr/api/access/datafile/9219" level="datafile">
<labl>fr.cdsp.ddi.elipss.ea25.xml</labl>
<notes level="file" type="DATAVERSE:CONTENTTYPE" subject="Content/MIME Type">text/xml</notes>
</otherMat>
```

The URL in the attribute `URI` is the URL from where the XML file containing variable
level metadata can be fetched.

If finding URL of the XML file is not possible or feasible, there is a possibility of
uploading individual XML files or a ZIP archive of XML files. It is described in detail
in the following sections.

A [sample CSV](../data/surveys.csv) file can be found in the repository and it can
be used to import sample data into the application for developmental purposes.

## Importing survey data

Once the application is running in the local environment, sample data can be imported
by visiting [`import page`](https://request-pprd.sciencespo.fr/import/ddi).
This page will request the admin credentials and for the default Docker environment, the
username and password are `request-ddi` and `request-ddi-secret`. Once the user has been
successfully authenticated, following page will be rendered:

![Import CSV](../docs/imgs/request-import.png)

If we look into [surveys.csv](../data/surveys.csv) file, the `url` column is empty for
few entries. When there is no possibility to fetch the XML file from the remote data
repository, it is **compulsory** to upload the XML files before uploading the CSV file
with the list of surveys. Therefore, first step is to upload XML files that are
provided in [xmls](../data/xmls/) folder by clicking `Déposer les fichiers XML et/ou ZIP`

> [!TIP]
> Note that it is possible to upload either multiple XML files or a ZIP file containing
all the XML files. We recommend to use ZIP file when there are more than 10 XML files
to upload. At the end of import process, a dialogue appears showing the stats of
imported surveys as shown below:

![Import XML Success](../docs/imgs/request-import-xml-success.png)

Once the necessary XML files have been uploaded, we can upload the CSV file which will
create asynchronous tasks in the background to fetch XML (either from remote or local),
parse XML and populate the DB. This can be done by clicking `Importer un fichier CSV`
and choosing the [surveys.csv](../data/surveys.csv) file provided in the repo. If there
are surveys in the CSV that do not have URL column, there will be a reminder to the
users to upload the XML files for those surveys, if not already done as follows:

![Import XML Upload Reminder](../docs/imgs/request-import-xml-reminder.png)

If the XML files have already been imported, this reminder can be safely ignored and
the import process can be continued by clicking `Continuer l'import`. The following message
will nb returned on successful import:

![Import CSV Success](../docs/imgs/request-import-csv-success.png)

When users click "Ok" in the above screenshot, they
will be redirected to a status page that shows the progress of importing data.

![Import Status](../docs/imgs/request-import-status.png)

Each line in the above screenshot is a background task and each background task is
a survey. If
there are any errors encountered during the import process, the detailed view of the
task will contain the error and relevant traceback which can be used to debug the issue.

More details on each survey like number of variables, time taken to import each survey
can be found in the server logs:

```bash
[request-ddi]   | DEBUG 2026-03-16 10:27:18,238 data_importer ⏱ Temps d'import — Survey 'Baromètre nucléaire (2005)', DOI 'doi:10.21410/7E4/DDDHXW', 174 Variables : Total 3.56 s, Temps per question 0.02 s
[request-ddi]   | DEBUG 2026-03-16 10:27:19,757 data_importer ⏱ Temps d'import — Survey 'Le baromètre de suivi de l'environnement IFEN-OIP (2001)', DOI 'doi:10.21410/7E4/MFVUFA', 60 Variables : Total 1.40 s, Temps per question 0.02 s
[request-ddi]   | DEBUG 2026-03-16 10:27:21,906 data_importer ⏱ Temps d'import — Survey 'Enquête interrégionale des phénomènes politiques (2004)', DOI 'doi:10.21410/7E4/TIGPOW', 83 Variables : Total 2.03 s, Temps per question 0.02 s
[request-ddi]   | DEBUG 2026-03-16 10:27:30,298 data_importer ⏱ Temps d'import — Survey 'French Election Study 2022 - vague 5 (ELIPSS 2022)', DOI 'doi:10.21410/7E4/DJRAYB', 301 Variables : Total 8.10 s, Temps per question 0.03 s
[request-ddi]   | DEBUG 2026-03-16 10:27:37,430 data_importer ⏱ Temps d'import — Survey 'Image de la science (2011)', DOI 'doi:10.21410/7E4/GQQZAH', 188 Variables : Total 6.75 s, Temps per question 0.04 s
[request-ddi]   | DEBUG 2026-03-16 10:27:46,849 data_importer ⏱ Temps d'import — Survey 'Dynamiques de mobilisation - vague 9 (ELIPSS 2015)', DOI 'doi:10.21410/7E4/NNX14W', 271 Variables : Total 8.85 s, Temps per question 0.03 s
[request-ddi]   | DEBUG 2026-03-16 10:27:54,512 data_importer ⏱ Temps d'import — Survey 'Faire face au Covid-19 - vague 9 (ELIPSS 2022)', DOI 'doi:10.21410/7E4/2I4VC0', 295 Variables : Total 7.35 s, Temps per question 0.02 s
[request-ddi]   | DEBUG 2026-03-16 10:28:00,506 data_importer ⏱ Temps d'import — Survey 'Pratiques numériques - vague 9 (ELIPSS 2023)', DOI 'doi:10.21410/7E4/I5KTVF', 242 Variables : Total 5.65 s, Temps per question 0.02 s
[request-ddi]   | DEBUG 2026-03-16 10:28:06,251 data_importer ⏱ Temps d'import — Survey 'Enquête annuelle - vague 12 (ELIPSS 2025)', DOI 'doi:10.21410/7E4/AAZEFB', 196 Variables : Total 5.49 s, Temps per question 0.03 s
[request-ddi]   | DEBUG 2026-03-16 10:28:12,727 data_importer ⏱ Temps d'import — Survey 'Enquête annuelle - vague 9 (ELIPSS 2022)', DOI 'doi:10.21410/7E4/DG1NAC', 212 Variables : Total 6.00 s, Temps per question 0.03 s
[request-ddi]   | INFO 2026-03-16 10:28:12,796 timing ⏱ La fonction 'form_valid' a pris 58.314 secondes.
[request-ddi]   | DEBUG 2026-03-16 10:28:12,796 timer Endpoint: dispatch | Time: 58.3635s
[request-ddi]   | DEBUG 2026-03-16 10:28:12,796 logging URL: /upload-csv-collection/ | Total time: 58.3650s | Method: POST
[request-ddi]   | INFO 2026-03-16 10:28:12,801 log "POST /upload-csv-collection/?force_update=true HTTP/1.1" 200 246
```

Once the data has been successfully uploaded, the application is ready and metadata
can be searched by visiting [`http://localhost:8000/`](http://localhost:8000/).

## Importing a survey from a single CSV file

A survey can also be imported without any XML file, from a single CSV file containing both
the survey information and its variables. This is done from the page
`/import/csv` (menu `Import de données` > `Import via CSV`). The format of the file is
described in [import-formats.md](design/import-formats.md).

The `Url` column is optional. It is the base URL of the Dataverse hosting the survey
(_e.g._ `https://data.sciencespo.fr`) and requires a DOI as `Id`. When it is given, the
study fields left empty in the CSV (`Title`, `Lang`, `Author`, `Producer`, `Distributor`,
`StartDate`, `GeographicCoverage`, `GeographicUnit`, `UnitOfAnalysis`, `Contact`) are
completed during the import from the Dataverse API of that server, which finds the survey
from its DOI. Values already present in the CSV are never overwritten. There is no default
server: without `Url`, nothing is fetched and `Title` is required.

Importing a survey that already exists behaves as for the XML import: it is skipped unless
the option "Ignorer les doublons et mettre à jour les variables" is checked, in which case
the survey is updated. Variables removed from the file are not deleted from the database.
The progress of the imports can be followed on `/import/status/`.
