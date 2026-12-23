# StickForStats: the documents in this directory

One line for each document. The release notes and `KNOWN_ISSUES.md` at the root say what a version does and what it does not.

## For a researcher who uses the site

- [VERIFIER_GUIDE.md](VERIFIER_GUIDE.md): how to prepare a text and its tables for the Verifier, how a result is matched to columns, and what the analysis hub and the genomics page expect.
- [examples/verifier/](examples/verifier/): the example tables and texts of that guide, and the script that writes them.
- [WHAT_THE_APPLICATION_IMPORTS.md](WHAT_THE_APPLICATION_IMPORTS.md): the kinds of file that the application imports, and what the replication scripts download.
- [WORKED_EXAMPLE_RNA_SEQ.md](WORKED_EXAMPLE_RNA_SEQ.md): one public RNA-seq study from its accession to the exported script, by the API and through the genomics page.

## For a developer

- [API_DOCUMENTATION.md](API_DOCUMENTATION.md): the routes of the API by category, with requests and answers.
- [CLI_QUICKSTART.md](CLI_QUICKSTART.md): the command-line client `sfs`, which sends requests to a running server.
- [INGESTION_ARCHITECTURE.md](INGESTION_ARCHITECTURE.md): how the Verifier reads the files of an upload, and what of it is not implemented.
- [FRONTEND_COMPONENTS.md](FRONTEND_COMPONENTS.md): the components of the client for causal inference and mixed models.
- [MULTI_LANGUAGE_SUPPORT.md](MULTI_LANGUAGE_SUPPORT.md): how the translations of the client are organized and how to add one.

## For the operator of a server

- [DEPLOYMENT_RUNBOOK.md](DEPLOYMENT_RUNBOOK.md): the procedure for one host with Docker Compose, written for the closed beta. The procedure of a release and of its rollback is [DEPLOY.md](../DEPLOY.md) at the root.

## Releases

- [RELEASE_NOTES_v1.3.0.md](RELEASE_NOTES_v1.3.0.md): what changed from version 1.2.0 to version 1.3.0.
- [RELEASE_NOTES_v1.1.0.md](RELEASE_NOTES_v1.1.0.md): the notes of version 1.1.0, kept as a record of that release.
