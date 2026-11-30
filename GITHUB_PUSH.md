# Synchronizing this project with GitHub

This folder is a project snapshot and may not contain Git metadata. Before publishing it to an existing repository, verify the current branch and remote history, then compare files rather than initializing an unrelated history or pushing this folder over `main`.

Recommended publication sequence:

1. Work from a Git checkout of the existing repository and preserve its history.
2. Fetch the current `main` branch and create `chore/synchronize-latest-local-project` from it.
3. Copy or reconcile intentional files from this snapshot. Review remote-only files, especially evaluation artifacts and earlier model assets, before removing or replacing anything.
4. Keep `.env` files, virtual environments, `node_modules`, caches, uploads, logs, and temporary output out of the commit. Keep `.env.example` files.
5. Check every model checkpoint's architecture and metadata before substitution. Each checkpoint in this snapshot is below GitHub's 100 MB per-file limit; the combined size is approximately 84 MiB. Consider Git LFS if model size or repository growth makes ordinary Git impractical.
6. Review the complete staged diff, run the documented checks, commit the changes, and push the feature branch.
7. Open a pull request against `main` and leave it open for review. Do not force-push or merge automatically.

The current local application uses three checkpoints in `model/`. Earlier repository assets with different filenames and architectures are not drop-in replacements. Do not delete those older assets or evaluation outputs unless a reviewer confirms they are obsolete.

Never commit credentials, private images, or personal data.
