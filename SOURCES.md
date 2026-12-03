# Data sources and references

## Transport data

The dataset is attributed to the Hong Kong Transport Department and was obtained through [DATA.GOV.HK](https://data.gov.hk/). The supplied workbooks carry an export date of 2026-09-24.

| File | Contents |
|---|---|
| COMPANY_CODE.csv | Operator dictionary |
| ROUTE.csv | Route metadata and full fares |
| STOP.csv | Stop identifiers and coordinates |
| RSTOP.csv | Route branches and ordered stop occurrences |

Despite their extensions, these files contain XLSX workbooks. Source filenames, SHA-256 checksums, export metadata, row counts and transformation rules are recorded in [the import report](design/import_report.json). Sectional FARE data is not included or imported.

The specific dataset download URL and access date are not recorded in the supplied snapshot. The portal link identifies the source platform rather than an exact download. Third-party data remains subject to its applicable source terms.

## Technology references

- [Flask documentation](https://flask.palletsprojects.com/)
- [Jinja documentation](https://jinja.palletsprojects.com/)
- [SQLite documentation](https://www.sqlite.org/docs.html)
- [openpyxl documentation](https://openpyxl.readthedocs.io/)

Dependencies retain their respective licenses. The interface uses local system font stacks; no commercial font files or external font services are bundled.
