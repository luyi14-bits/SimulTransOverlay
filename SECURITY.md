# Security policy

Report sensitive issues privately to the repository maintainer. Avoid posting user recordings, transcripts, credentials or unredacted diagnostics in public issues.

## Desktop application

- The app processes audio and subtitles locally. It captures playback on the selected Windows output device. Hiding the overlay leaves processing active until exit.
- The offline edition uses verified models beside the executable and never downloads missing files. Its settings are separate from the standard edition.
- In the standard edition, missing models are downloaded from Hugging Face and Argos over HTTPS. The loaders verify pinned files before loading. Set `SIMULTRANS_OFFLINE=1` to prohibit model downloads.
- The settings dialog exports a limited diagnostic inventory. File replay reports requested with `--input` contain source text and translations.
- The optional Python network clients require explicit selection by the caller. The desktop app uses the built-in translator. Do not put API credentials in the repository.
- Review [the dependency inventory](docs/SBOM.md) and [third-party notices](THIRD-PARTY-LICENSES.md) before distributing a build.
